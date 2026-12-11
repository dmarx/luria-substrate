"""One-time native migration, not an independently authored documentation store."""
import uuid
from luria_substrate import Placement, Segment
from luria_substrate.documentation import install_passages, review_document
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve


def main():
    with Journal("record/transactions", validate=check) as j:
        r = j.record
        assert r.head == 21
        tx = r.transaction(actor="ChatGPT", reason="Implement owner-requested composable documentation dogfood (#23/#43/#44); no new governing policy")
        passage_type = install_passages(tx, r)
        def make(code, text, premises=(), children=(), *, typ=None, query=None):
            oid, pub, review = (str(uuid.uuid4()) for _ in range(3))
            f = tx.fragment(text, authors=["ChatGPT"], source="Current native project record; prior requirements/handoff retained in Git")
            tx.composition([Placement.slice(f, 0, len(text))], object_id=oid, code=code,
                type_id=typ or resolve(r, "DOCUMENTATION"),
                properties={resolve(r, "documentation-publication-view"): pub, resolve(r, "documentation-reliance-view"): review})
            pseg = [Segment.follow(oid), *[Segment.follow(c[1]) for c in children]]
            if query:
                pseg.append(Segment.query(query))
            tx.view(pseg, object_id=pub, code=code+"-PUBLICATION")
            tx.view([Segment.follow(oid), Segment.follow(pub), *[Segment.follow(resolve(r, x)) for x in premises],
                     *[Segment.follow(c[2]) for c in children]], object_id=review, code=code+"-RELIANCE")
            return oid, pub, review
        authority = make("PASS-AUTHORITY", """
## Identity, transactions and authority

Native UUIDs identify knowledge independently of public codes and physical handles. Immutable revisions and independently supported assertions retain actor, attribution and history. Changes publish through expected-head transactions; maintained facts, history, search and validation commit atomically. The Git-portable native journal is the collaboration authority. Derived exports and disposable database materializations are not alternative authorities. Review a conflicting semantic contribution rather than merging competing journal files mechanically.
""", ("ADR-001", "ADR-002", "ADR-003", "ADR-004", "DP-002", "DP-005"), typ=passage_type)
        realization = make("PASS-REALIZATION", """
## Material, realization and review

Preserve attributed immutable fragments, versioned compositions and occurrence-specific source maps. Live views follow or pin material and query membership; immutable captures preserve the committed base, exact text and source correspondence. A changed decision can invalidate independently authored prose even when its bytes do not change. A review capture is an explicit baseline, not a replacement for semantic judgment. Reuse passages by following their publication views and review dependent artifacts separately. A historical citation stays pinned.
""", ("ADR-005", "ADR-006", "DP-011"), typ=passage_type)
        boundary = make("PASS-ACCEPTANCE", """
## Acceptance boundaries

The substrate is an experimental embedded Python/SQLite knowledge database, not yet a production replacement for Luria. Import mapping preserves authored bytes and interpreted values, with explicit unsupported cases; declared defaults are not written into documents. Scoped native rule/Clingo comparisons are not full lint parity. JSON is the default; compact and interned are opt-in until representative measurements justify a change. Verify recovery and copy migration before relying on production data. An embedded trusted API is not a security boundary: an untrusted agent must not receive direct database, shell or filesystem write authority.
""", ("ADR-003", "ADR-007", "ADR-008", "ADR-009", "ADR-010", "ADR-014"), typ=passage_type)
        requirements = make("DOC-REQUIREMENTS", """
# Requirements and acceptance boundaries

The purpose is shared, attributable human/agent research knowledge with independently evolving ontology, incremental governance, reusable passages and reproducible context/manuscripts. Adopted decisions, rationale and standing live in the native record; this document is an authored explanation, not governing policy.

Before a replacement claim: verify representative source mapping and successive native history; compare complete scoped lint outputs against independent oracles; measure larger pinned corpus workloads, local mutations, search, memory, disk and WAL; validate recovery and controlled integration. The owner decides acceptance.

See the [live backlog](https://github.com/dmarx/luria-substrate/issues) and [historical requirements](https://github.com/dmarx/luria-substrate/blob/bcaac636f4286db4492f571d9ac8d6dc770353db/docs/requirements.md).
""", ("DP-004", "DP-010"), children=(authority, realization, boundary))
        q = tx.define_query(kind="composition", standing=True, order="code")
        evidence = tx.bind(q, {"type": resolve(r, "OBSERVATION"), "standing": resolve(r, "Active")})
        handoff = make("DOC-HANDOFF", """
# Handoff: start here

From a fresh checkout, use Python 3.11+ with SQLite FTS5. Run from the repository root:

""" + chr(96)*3 + """sh
python -m luria_substrate.project_record context
python -m luria_substrate.project_record list
python -m luria_substrate.project_record check
python -m unittest discover -s tests -v
python -m luria_substrate.project_record document DOC-ROADMAP
""" + chr(96)*3 + """

Install the pinned optional Luria reader and Clingo for independent integration tests; skipped tests are not parity evidence. See the [integration guide](https://github.com/dmarx/luria-substrate/blob/main/docs/luria-integration.md) and [historical handoff](https://github.com/dmarx/luria-substrate/blob/bcaac636f4286db4492f571d9ac8d6dc770353db/docs/handoff.md).

Consult [open work](https://github.com/dmarx/luria-substrate/issues) before contributing. File observations and decisions with evidence in native transactions; owner review remains authoritative. The appended active observations below are a live query, not a claim that all findings generalize to the current code.
""", ("GL-001",), children=(authority, realization, boundary), query=evidence)
        j.append(tx)
        for item in (authority, realization, boundary, requirements, handoff):
            review_document(j, item[0], actor="ChatGPT", reason="Initial author review of composed material and premises; not owner policy approval", expected_head=r.head)
        assert r.head == 27


if __name__ == "__main__":
    main()
