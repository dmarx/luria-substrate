"""Extend the registered verification pilot, without executing it."""
import argparse
import json
from pathlib import Path

from luria_substrate import Placement, Segment
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve
from luria_substrate.publication_profiles import select
from luria_substrate.documentation import inspect

def prepare(root):
    with Journal(root,validate=check) as j:
        r=j.record
        assert r.head==123
        def oid(code): return resolve(r,code)
        protocol=oid("PROTOCOL-VERIFICATION-STEWARDSHIP")
        old=r.get(protocol)
        previous=r.realize(protocol).text
        assert old.number==1
        assert r.resolve("PROTOCOL-VERIFICATION-LIFECYCLE") is None
        for code in ("addresses-requirement","procedure-for","applies-in-context",
                     "origin","description","PROTOCOL","SOURCE"):
            assert not r.get(oid(code)).data["withdrawn"],code
        print("STEWARDSHIP_GROUNDS",r.realize(oid("DP-013")).text,flush=True)
        print("EXISTING_VERIFICATION_REQUIREMENTS",json.dumps({
            c:r.realize(oid(c)).text for c in ("REQ-024","REQ-044","REQ-045","REQ-046","REQ-047")}),flush=True)
        t=r.transaction(actor="ChatGPT",reason="Owner directs lifecycle intention and conditional persistence exercise within registered verification stewardship pilot")
        source=t.create(code="SRC-VERIFICATION-LIFECYCLE-DISCUSSION",type_id=oid("SOURCE"),
            properties={oid("source-title"):"Participant report of owner direction to annotate conditional persistence and intended temporariness; implementation tracked in PR 163",
                        oid("source-locator"):"https://github.com/dmarx/luria-substrate/pull/163"})
        theory=t.create(code="SRC-VERIFICATION-CLAIM-1699",type_id=oid("SOURCE"),
            properties={oid("source-title"):"Nucleation CLAIM-1699@2 (Active): lost grounds let a constraint be wrongly dropped or wrongly kept",
                        oid("source-locator"):"https://github.com/dmarx/nucleation/blob/8c02008f6044ffd7e10cb9337726b4428e4ce72a/record/claims.d/CLAIM-1699.md"})
        # Broaden the existing origin relation deliberately, preserving all previous endpoints.
        origin=oid("origin")
        definition=r.get(origin).data["ontology"]
        assert oid("PROTOCOL") not in definition["source_types"]
        desc=oid("description")
        def field(code,description,kind="string",**kw):
            assert r.resolve(code) is None,code
            return t.define_field(kind,code=code,properties={desc:description},**kw)
        terms=[]
        for name in ("enduring","conditional","temporary","mixed","unknown"):
            terms.append(t.create("term",code="lifecycle-"+name,properties={desc:"Authored lifecycle intention: "+name+". Not a current disposition."}))
        vocab=t.vocabulary(terms,code="lifecycle-intentions",properties={desc:"Declared intended persistence, not actual validity or authority to retire."})
        intent=field("lifecycle-intention","Attributed initial or subsequent lifecycle intention.","term",vocabulary=vocab)
        pin=field("lifecycle-subject-revision","Exact native identity/revision pair or full external Git SHA, path and symbol; no inferred identity.","json")
        purpose=field("lifecycle-purpose","Purpose and protective or investigative scope.")
        persistence=field("persistence-grounds","Authored conditions warranting continued existence; not evaluated truth.",many=True)
        reconsider=field("reconsideration-triggers","Conditions prompting review, not mutation.",many=True)
        retirement=field("retirement-considerations","Conditions and evidence preservation to consider before retirement.",many=True)
        rationale=field("lifecycle-rationale","Limitations, dependencies, uncertainty and rationale.")
        typ=t.define_type(code="LIFECYCLE-INTENT",fields=[intent,pin,purpose,persistence,reconsider,retirement,rationale],required=[intent,pin,purpose],closed=True,properties={desc:"Independently attributable lifecycle intention concerning an exact subject revision; multiple potentially disagreeing records may coexist."})
        target=t.define_predicate(code="lifecycle-intent-for",source_types=[typ],properties={desc:"Identity discovery of a lifecycle intention. Exact subject revision remains in the authored intent; no automatic action."})
        t.revise_definition(origin,{**definition,"source_types":sorted(set(definition["source_types"])|{oid("PROTOCOL"),typ})})
        body="""\n## Lifecycle intention and conditional persistence exercise

This extension investigates whether proportionate authored lifecycle grounds improve successor ability to distinguish justified retention, review, replacement and retirement. It addresses existing REQ-044 through REQ-047 and applies DP-013; it establishes no new project-wide retention principle or automatic garbage collection rule.

Before execution freeze the approved protocol revision, native head, exact Git revision and comparison scope. Sample a temporary diagnostic, an enduring regression guard, a diagnostic that may acquire an independent ongoing purpose, and an inherited mechanism whose intent is unknown. If actual examples do not exist, use explicitly labeled disposable fixtures; never manufacture historical author intent. For external mechanisms identify full Git SHA, path and symbol or configuration condition; a SOURCE locator is not a native identity for the function. For native material retain identity and exact revision or selection; annotations on old revisions remain historical. Use independently attributable LIFECYCLE-INTENT compositions with native fields, exact revision descriptions and lifecycle-intent-for identity edges where native subjects exist. Do not require annotations on every object.

For each sample preserve independently attributable purpose, protected behavior or inquiry, context, declared lifecycle intention (enduring, conditional, temporary, mixed, unknown), persistence grounds, reconsideration triggers, retirement considerations, dependencies, evidence locators, limitations and recovery costs. Conditions may be open questions or authored judgments, not necessarily executable expressions. Missing intention or missing evidence is unknown; not an instruction to retain or retire. Dates trigger review only. Distinguish an author prediction from a verified current condition.

Exercise both directions: a quiet enduring guard with known consequential faults; a diagnostic whose motivating uncertainty is resolved; a diagnostic with resolved original purpose but independently justified ongoing protection; and an unknown or contested case. Preserve original intention and subsequent grounds separately, including disagreement. The successor must identify what would change the judgment and whether replacement preserves distinct contexts, independence, negative controls and restoration ability. Report resolved, ongoing, contested, unknown and not evaluated as separate conditions without collapsing them into a single usefulness score.

For a bounded comparison, prepare matched cases with and without available lifecycle grounds, fixing source revision, available evidence and resource budget; preserve independently justified expected distinctions and allow inconclusive answers. If the same evaluator sees both versions, counterbalance order and report carryover; do not claim a blinded or controlled result unless those conditions are established. Compare ability to reconstruct purpose, discover changed conditions, avoid wrongful removal or retention, and propose warranted next actions, alongside authoring and review effort. No claim of general superiority from illustrative examples.

Produce attributed observations and separate proposed lifecycle dispositions with exact evidence and current scope. A satisfied retirement consideration, an expired date, an annotation, or a useful review signal never authorizes mutation or deletion. Review both original and newly acquired grounds, dependent capabilities, evidence preservation, and decision authority. Preserve execution provenance under the existing experimental-protocol scheme. No actual retirement or test suite change in this exercise; any subsequent retirement requires separately reviewed owner authorization. Publish the exact revised protocol for review before execution.
"""
        body += "\\n".replace("\\n","\n") + "Provenance: owner direction (SRC-VERIFICATION-LIFECYCLE-DISCUSSION, participant report; PR 163) and Nucleation CLAIM-1699@2 (SRC-VERIFICATION-CLAIM-1699, pinned source). The initial registration preview 49151225590 rejected origin edges from PROTOCOL as inadmissible; the owner subsequently encouraged ontology development, so this registration deliberately broadens origin to protocol and lifecycle-intent sources.\n"
        f=t.fragment(body,authors=["ChatGPT"])
        step=t.composition([Placement.slice(f,0,len(body))],code="PROTOCOL-VERIFICATION-LIFECYCLE",type_id=oid("PROTOCOL"))
        t.relate(step,oid("procedure-for"),oid("UNDERTAKING-VERIFICATION"))
        for code in ("REQ-044","REQ-045","REQ-046","REQ-047"):
            t.relate(step,oid("addresses-requirement"),oid(code))
        t.relate(step,origin,source)
        t.relate(step,origin,theory)
        t.relate(protocol,origin,source)
        # Dogfood an authored lifecycle intention for the pilot itself, not an execution result.
        note="\\n## Lifecycle intention of the verification pilot\\n\\nThe pilot is conditional on unresolved verification stewardship questions. Review when the bounded experiment has produced interpretable evidence. Retire or replace the experimental procedure only after preserving findings and considering independent continuing purposes. No automatic action.\\n".replace("\\n","\n")
        nf=t.fragment(note,authors=["ChatGPT"])
        obj=t.composition([Placement.slice(nf,0,len(note))],code="LIFECYCLE-VERIFICATION-PILOT",type_id=typ,properties={intent:terms[1],pin:[protocol,2],purpose:"Investigate lifecycle stewardship and test protection",persistence:["Unresolved verification stewardship questions"],reconsider:["Bounded experiment produces interpretable evidence"],retirement:["Preserve findings and consider continuing purposes"],rationale:"Conditional intention, not an assessment or authorization."})
        t.relate(obj,target,protocol)
        t.relate(obj,origin,source)
        addition="\nLifecycle extension: conduct the separately authored lifecycle intention and conditional persistence exercise (PROTOCOL-VERIFICATION-LIFECYCLE) under the same frozen registration. Preserve original author intention and current assessment independently; never infer retirement authority from lifecycle annotations. Review both procedure components before execution.\n"
        t.replace_range(protocol,len(previous),len(previous),addition,authors=["ChatGPT"])
        view=oid("VIEW-VERIFICATION-PROTOCOL")
        # Preserve the original view identity; revise its segment sequence using
        # the ordinary realization edit API, inspected before execution.
        t.revise_view(view,[Segment.follow(protocol),Segment.follow(step)])
        j.append(t)
        assert r.get(protocol).number==2 and r.realize(protocol,1).text==previous
        assert r.get(step).data["type_id"]==oid("PROTOCOL")
        assert not r.findings() and not r.obligations()
        assert {x[2] for x in r.lookup("outgoing",(obj,target))}=={protocol}
        assert r.get(obj).data["properties"][pin]==[protocol,2]
        assert {source,theory} <= {x[2] for x in r.lookup("outgoing",(step,origin))}
        result=select(r,oid("PUB-VERIFICATION-STEWARDSHIP"))
        assert "Lifecycle intention and conditional persistence exercise" in result.text
        assert "No actual retirement" in result.text
        assert inspect(r,oid("DOC-HANDOFF")).status=="fresh"
        # The pilot only registers a procedure; no execution or retirement
        # occurs in this transaction.
        assert not any(c.operation in ("withdraw","supersede") for c in t._commands.values())
    with Journal(root,validate=check) as j:
        assert j.record.head==124
        assert "Lifecycle intention and conditional persistence exercise" in select(j.record,resolve(j.record,"PUB-VERIFICATION-STEWARDSHIP")).text
    print("LIFECYCLE_ENTRY="+json.dumps((root/"000124.json").read_text()),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("journal",type=Path)
    prepare(p.parse_args().journal)
