using Test, TOML
# Finite, acyclic, typed set algebra. Witnesses are alternative finite sets of
# input assertion labels, not a proof DAG or full negative provenance.
struct Rel
    columns::Vector{String}
    types::Vector{String}
    rows::Dict{Tuple,Set{Tuple}}
end
emptyrel(c,t)=Rel(String.(c),String.(t),Dict{Tuple,Set{Tuple}}())
function put!(r,key,proofs)
    union!(get!(r.rows,key,Set{Tuple}()),proofs)
    r
end
function load_relations(doc)
    domains=doc["domains"]
    out=Dict{String,Rel}()
    for (name,d) in doc["relations"]
        c,t=d["columns"],d["types"]
        length(c)==length(t)==length(unique(c)) || error("invalid schema")
        r=emptyrel(c,t)
        for row in d["rows"]
            v=Tuple(row["values"])
            length(v)==length(t) && all(v[i] in domains[t[i]] for i in eachindex(t)) || error("invalid value")
            put!(r,v,Set{Tuple}([(row["witness"],)]))
        end
        out[name]=r
    end
    out
end
function same_schema(a,b)
    a.columns==b.columns && a.types==b.types || error("incompatible relation signatures")
end
function evaluate(e,env)
    op=e["op"]
    if op=="ref"
        return env[e["name"]]
    elseif op=="rename"
        a=evaluate(e["input"],env)
        c=[get(e["mapping"],n,n) for n in a.columns]
        length(unique(c))==length(c) || error("rename collision")
        return Rel(c,a.types,deepcopy(a.rows))
    elseif op=="project"
        a=evaluate(e["input"],env)
        c=String.(e["columns"])
        length(unique(c))==length(c) || error("duplicate projection")
        idx=[something(findfirst(==(n),a.columns)) for n in c]
        r=emptyrel(c,a.types[idx])
        for (k,v) in a.rows
            put!(r,Tuple(k[i] for i in idx),v)
        end
        return r
    elseif op in ("union","difference","join")
        a,b=[evaluate(x,env) for x in e["args"]]
        if op!="join"
            same_schema(a,b)
            r=emptyrel(a.columns,a.types)
            for (k,v) in a.rows
                (op=="union" || !haskey(b.rows,k)) && put!(r,k,v)
            end
            if op=="union"
                for (k,v) in b.rows; put!(r,k,v); end
            end
            return r
        end
        shared=intersect(a.columns,b.columns)
        ia=[findfirst(==(n),a.columns)::Int for n in shared]
        ib=[findfirst(==(n),b.columns)::Int for n in shared]
        a.types[ia]==b.types[ib] || error("incompatible join domains")
        extra=findall(n->!(n in shared),b.columns)
        r=emptyrel(vcat(a.columns,b.columns[extra]),vcat(a.types,b.types[extra]))
        for (ka,va) in a.rows, (kb,vb) in b.rows
            all(ka[i]==kb[j] for (i,j) in zip(ia,ib)) || continue
            key=(ka..., (kb[j] for j in extra)...)
            proofs=Set{Tuple}(Tuple(sort!(unique!(collect((p...,q...))))) for p in va for q in vb)
            put!(r,key,proofs)
        end
        return r
    end
    error("unsupported op: "*op)
end
function assess(rule,env)
    l=evaluate(rule["left"],env); r=evaluate(rule["right"],env)
    same_schema(l,r)
    negative=haskey(rule,"negative") ? env[rule["negative"]] : emptyrel(l.columns,l.types)
    same_schema(l,negative)
    Dict(k=>(status=haskey(negative.rows,k) ? :explicit_conflict :
                   haskey(r.rows,k) ? :recorded :
                   rule["complete"] ? :missing_in_scope : :unknown,
             witnesses=copy(v),positive=get(r.rows,k,Set{Tuple}()),
             negative=get(negative.rows,k,Set{Tuple}()))
         for (k,v) in l.rows)
end
function interpret(policy, assessment)
    pending=Set(k for (k,v) in assessment if v.status!=:recorded)
    # No mutations or logical negations are manufactured by interpretation.
    policy=="derive-candidate" && return (candidates=Set(k for k in pending if assessment[k].status!=:explicit_conflict),conflicts=Set(k for k in pending if assessment[k].status==:explicit_conflict))
    policy=="review" && return (review=pending,)
    policy=="enforce" && return (accepted=isempty(pending),)
    policy=="investigate" && return (findings=pending,)
    error("unknown policy")
end
doc=TOML.parsefile(joinpath(@__DIR__,"relational-specs.toml"))
env=load_relations(doc)
rules=Dict(r["name"]=>r for r in doc["rules"])
@testset "Reflective expressions and independent operational interpretation" begin
    inherit=rules["inherit-membership"]
    actual=assess(inherit,env)
    key=("Socrates","Mammal")
    @test Set(keys(actual))==Set([key])
    @test actual[key].status==:explicit_conflict
    @test actual[key].witnesses==Set([("i1","s1"),("i2","s1")])
    @test !haskey(actual,("Socrates","Species"))
    @test interpret("derive-candidate",actual).conflicts==Set([key])
    @test isempty(interpret("derive-candidate",actual).candidates)
    @test !interpret("enforce",actual).accepted
    @test interpret("investigate",actual).findings==Set([key])
    # Same expressions, different scope and evidence; no evaluator changes.
    no_neg=deepcopy(env); empty!(no_neg["negative_instance"].rows)
    @test assess(inherit,no_neg)[key].status==:unknown
    closed=merge(inherit,Dict("complete"=>true))
    @test assess(closed,no_neg)[key].status==:missing_in_scope
    both=deepcopy(env); put!(both["instance"],key,Set{Tuple}([("i4",)]))
    @test assess(inherit,both)[key].status==:explicit_conflict
    @test assess(inherit,both)[key].positive==Set([("i4",)])
    @test assess(inherit,both)[key].negative==Set([("n1",)])
    @test assess(rules["subtype-transitivity"],env)[("Human","Animal")].status==:unknown
    # Remove one witness, then the last: independent expectation.
    one=deepcopy(env)
    delete!(one["instance"].rows[("Socrates","Human")],("i1",))
    @test assess(inherit,one)[key].witnesses==Set([("i2","s1")])
    delete!(one["instance"].rows,("Socrates","Human"))
    @test isempty(assess(inherit,one))
    # Historical review coverage includes withdrawn inputs by explicit inventory.
    coverage=assess(rules["migration-coverage"],env)
    @test interpret("review",coverage).review==Set([("split","old-answer")])
    @test coverage[("split","retained-edge")].status==:recorded
    # Incorrect endpoint domains and set signatures must not silently compose.
    bad=Dict("op"=>"join","args"=>[Dict("op"=>"ref","name"=>"instance"),Dict("op"=>"rename","mapping"=>Dict("assertion"=>"class"),"input"=>Dict("op"=>"ref","name"=>"affected"))])
    @test_throws ErrorException evaluate(bad,env)
    # The same authored algebra expresses a missing-row query.
    d=Dict("op"=>"difference","args"=>[rules["migration-coverage"]["left"],rules["migration-coverage"]["right"]])
    @test Set(keys(evaluate(d,env).rows))==Set([("split","old-answer")])
end
println("REFLECTIVE_ALGEBRA_COMPLETE: finite acyclic rules; no recursive closure, incremental evaluator, or production integration")
