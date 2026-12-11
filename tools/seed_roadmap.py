"""One-time migration of the current roadmap through native authoring APIs."""
from pathlib import Path

from luria_substrate import Placement, Segment
from luria_substrate.documentation import install, review_document
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve


def main():
    with Journal("record/transactions", validate=check) as j:
        r = j.record
        assert r.head == 18, "review the new head before authoring"
        tx = r.transaction(actor="ChatGPT", reason="Implement owner-requested documentation and publication pilot (#43/#44); authored planning guidance, not governing policy")
        typ, pub_field, review_field = install(tx)
        import uuid
        doc, pub, review = (str(uuid.uuid4()) for _ in range(3))
        text = Path("tools/roadmap-migration.md").read_text(encoding="utf-8")
        f = tx.fragment(text, authors=["ChatGPT"], source="GitHub issues #43/#44 and historical roadmap")
        tx.composition([Placement.slice(f, 0, len(text))], object_id=doc,
            code="DOC-ROADMAP", type_id=typ, properties={pub_field: pub, review_field: review})
        tx.view([Segment.follow(doc)], object_id=pub, code="DOC-ROADMAP-PUBLICATION")
        premises = [resolve(r, c) for c in ("ADR-002", "ADR-006", "ADR-008", "ADR-009", "ADR-010", "ADR-014")]
        tx.view([Segment.follow(doc), *[Segment.follow(p) for p in premises]],
                object_id=review, code="DOC-ROADMAP-RELIANCE")
        j.append(tx)
        review_document(j, doc, actor="ChatGPT", reason="Initial author review of roadmap against the recorded premises; not owner approval or validation of research completion", expected_head=r.head)


if __name__ == "__main__":
    main()
