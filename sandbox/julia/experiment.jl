using Test
# Independent finite relation model, before importing categorical libraries.
const Pin = Tuple{Symbol,Int}
struct Participation
    assertion::Symbol
    role::Symbol
    position::Int
    target::Pin
end
function project_pairs(rows)
    Set((a.target,b.target) for a in rows for b in rows
        if a.assertion==b.assertion && a.role==:input && b.role==:output)
end
@testset "Role incidence vs pair projections" begin
    a,b,c=(:A,1),(:B,1),(:C,1)
    joint=[Participation(:j,:input,1,a),Participation(:j,:input,2,b),Participation(:j,:output,1,c)]
    separate=[Participation(:x,:input,1,a),Participation(:x,:output,1,c),
              Participation(:y,:input,1,b),Participation(:y,:output,1,c)]
    @test project_pairs(joint)==project_pairs(separate)
    @test length(Set(r.assertion for r in joint))==1
    @test length(Set(r.assertion for r in separate))==2
    split=[Participation(:s,:input,1,(:Q119,1)),
           Participation(:s,:output,1,(:Q119,2)),
           Participation(:s,:output,2,(:Q609,1))]
    @test ((:Q119,1),(:Q119,2)) in project_pairs(split)
    @test length(project_pairs(split))==2
    println("INCIDENCE: joint and separate share pair projection; split preserves identity across revisions")
end
using Catlab, AlgebraicRewriting
@testset "Categorical rewrite: explicit preservation interface" begin
    # DPO partial split: L = answer -> parent; K retains both vertices;
    # R adds child, redirects answer, links child to retained parent.
    L = @acset Graph begin
        V=2; E=1; src=[1]; tgt=[2]
    end
    K = Graph(2)
    R = @acset Graph begin
        V=3; E=2; src=[1,3]; tgt=[3,2]
    end
    rule=Rule(ACSetTransformation(K,L;V=[1,2]),
              ACSetTransformation(K,R;V=[1,2]))
    # Host also has unrelated retained lead -> parent (vertex 4).
    G = @acset Graph begin
        V=4; E=2; src=[1,4]; tgt=[2,2]
    end
    # vertex 3 is isolated; explicit match avoids choosing wrong answer.
    m=homomorphism(L,G;initial=(V=[1,2],E=[1]))
    res=rewrite_match(rule,m)
    expected=@acset Graph begin
        V=5; E=3; src=[1,5,4]; tgt=[5,2,2]
    end
    @test is_isomorphic(expected,res)
    @test nv(G)==4 && ne(G)==2
    println("DPO SPLIT: retained context survives, selected edge redirected; source graph unchanged")
    # Deleting parent without dealing with a second incident edge is blocked
    # by DPO, whereas the SPO policy permits removing dangling context.
    D=Graph(1)
    l=ACSetTransformation(D,L;V=[1])
    r=ACSetTransformation(D,D;V=[1])
    delete_rule=Rule(l,r)
    @test isempty(get_matches(delete_rule,G))
    spo=Rule{:SPO}(l,r)
    @test !isempty(get_matches(spo,G))
    println("DPO/SPO: same span, different admissible handling of attached context")
end
@testset "Quotient counterexample: query preservation is relative" begin
    q=Dict(:a=>:A,:b=>:A,:c=>:C)
    r1=Set([(:a,:c)])
    r2=Set([(:b,:c)])
    quotient(r)=Set((q[x],q[y]) for (x,y) in r)
    @test quotient(r1)==quotient(r2)
    @test (:a,:c) in r1 && !((:a,:c) in r2)
    println("QUOTIENT: equal coarse images do not preserve fine witness queries")
end
println("EXPERIMENT_COMPLETE")
