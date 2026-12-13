"""Disposable counterexample: subsumption, classification, and role assertions.

Not an adopted project ontology. Run with python -m project.metamodel_pilot.
"""
import json
from luria_substrate import RealizationRecord

def run():
    with RealizationRecord() as r:
        def tx(reason): return r.transaction(actor="metamodel pilot",reason=reason)
        def members(t): return {oid for _,oid in r.lookup("type_members",(t,))}
        def name(oid): return r.get(oid).data["code"]
        def names(ids): return sorted(map(name,ids))
        def emit(phase,**values): print(json.dumps({"phase":phase,**values},sort_keys=True),flush=True)
        def require(actual,expected):
            if actual!=expected: raise AssertionError((actual,expected))
        t=tx("same conceptual hierarchy, different independent authoring roles")
        umbrella=t.define_type(code="COMMITMENT")
        goal=t.define_type(code="GOAL")
        requirement=t.define_type(code="REQUIREMENT")
        narrow=t.define_type(code="SPECIAL-REQUIREMENT")
        subtype=t.define_predicate(code="conceptual-subtype-of")
        for a,b in [(goal,umbrella),(requirement,umbrella),(narrow,requirement)]: t.relate(a,subtype,b)
        g=t.create(code="goal-1",type_id=goal)
        q=t.create(code="req-1",type_id=requirement)
        n=t.create(code="special-1",type_id=narrow)
        t.commit(strict=True)
        def descendants():
            edges={tuple(v.data["relation"][::2]) for oid,k in r.facts("identity")
                   if k=="relation" and not (v:=r.get(oid)).data["withdrawn"]
                   and v.data["relation"][1]==subtype}
            found={umbrella}
            while True:
                next_=found|{a for a,b in edges if b in found}
                if next_==found: return found-{umbrella}
                found=next_
        def commitments(): return set().union(*(members(x) for x in descendants()))
        baseline=commitments()
        require(baseline,{g,q,n})
        emit("subsumption alone",categories=names(descendants()),instances=names(baseline),direct_umbrella=names(members(umbrella)))
        t=tx("optional metaclass of definitions with acceptance criteria conventions")
        note=t.define_field("string",code="criteria-policy")
        audited=t.define_type(code="CRITERIA-BEARING-DEFINITION",fields=[note],required=[note],closed=True)
        t.revise(requirement,type_id=audited,properties={note:"Each instance is expected to carry acceptance criteria."})
        t.revise(narrow,type_id=audited,properties={note:"Specialized acceptance criteria."})
        t.commit(strict=True)
        require(commitments(),baseline)
        require(members(audited),{requirement,narrow})
        emit("metaclass",categories=names(descendants()),instances=names(commitments()),criteria_bearing_definitions=names(members(audited)))
        # Same conceptual hierarchy and ordinary instance sets; different
        # classification and constraint outcomes after changing one definition.
        t=tx("missing metaclass field is observable, not a subsumption change")
        t.revise(requirement,properties={})
        t.commit()
        require(r.findings(requirement),{("required-field",requirement,audited,note)})
        require(commitments(),baseline)
        emit("metaclass contract finding",findings=sorted(x[0] for x in r.findings(requirement)),instances=names(commitments()))
        t=tx("repair definition and add predicate constrained by metaclass")
        t.revise(requirement,properties={note:"Criteria policy."})
        review=t.define_predicate(code="review-definition-with",source_types=[audited],target_types=[audited])
        good=t.relate(requirement,review,narrow)
        bad=t.relate(goal,review,requirement)
        t.commit()
        require(r.findings(good),set())
        require(r.findings(bad),{("inadmissible-source",bad,review,goal)})
        emit("endpoint restriction",valid=not r.findings(good),invalid=sorted(x[0] for x in r.findings(bad)))
        # A normal entity can be classified by the metaclass too. Existing
        # endpoint contracts constrain assigned type, not native kind.
        t=tx("negative control: metaclass is not a native-kind restriction")
        impostor=t.create(code="not-a-definition",type_id=audited,properties={note:"Policy."})
        false_accept=t.relate(impostor,review,requirement)
        t.withdraw(bad)
        t.commit(strict=True)
        require(r.get(impostor).kind,"entity")
        require(r.findings(false_accept),set())
        emit("limitation",ordinary_entity_admitted=True,endpoint_admitted=True)
        # Independent authored relation can represent the same role without
        # consuming structural classification. Compare the read results.
        t=tx("alternative relational role representation")
        role=t.create(code="CRITERIA-ROLE")
        role_pred=t.define_predicate(code="has-definition-role")
        for a in (requirement,narrow): t.relate(a,role_pred,role)
        t.commit(strict=True)
        relational={a for a,_,b in r.lookup("incoming",(role,role_pred))}
        require(relational,{requirement,narrow})
        emit("relational alternative",role_members=names(relational),metaclass_type_members=names(members(audited)),same_intended_definitions=relational=={v for v in members(audited) if r.get(v).kind=="type"})
        require(commitments(),baseline)
        emit("conclusion",subsumption_unchanged=True,metaclass_contract_independent=True,relational_alternative_available=True,kind_exclusivity_not_enforced=True)

if __name__=="__main__": run()
