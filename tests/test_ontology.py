import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from luria_substrate import (OntologyRecord, TextRecord, Placement, Selection,
                             ContractViolation, InvalidMutation, IncompatiblePlan)


def tx(record, reason="test"):
    return record.transaction(actor="maintainer", reason=reason)


class OntologyTests(unittest.TestCase):
    def test_contracts_findings_and_locality(self):
        with OntologyRecord() as r:
            t = tx(r)
            active = t.create("term", code="Active")
            proposed = t.create("term", code="Proposed")
            status = t.vocabulary([active, proposed])
            title = t.define_field("string")
            count = t.define_field("integer")
            extra = t.define_field()
            typ = t.define_type(fields=[title, count], required=[title], closed=True,
                                standing_vocabulary=status, require_standing=True)
            a = t.create(type_id=typ, standing=active, properties={title: "claim", count: 1})
            b = t.create(type_id=typ, properties={count: True, extra: None})
            t.commit()
            self.assertFalse(r.findings(a))
            self.assertEqual(r.findings(b), {
                ("required-field", b, typ, title),
                ("undeclared-field", b, typ, extra),
                ("required-standing", b, typ, ""),
                ("invalid-value-type", b, count, "0"),
            })
            t = tx(r)
            t.revise(a, code="CLAIM-001")
            result = t.commit()
            self.assertEqual(result.operators["contract_finding"].evaluated, 0)
            t = tx(r)
            t.revise(b, standing=proposed, properties={title: "corrected", count: 2})
            t.commit(strict=True)
            self.assertFalse(r.findings())
            # A new contract is versioned data; prior instance revision is intact.
            spec = r.get(typ).data["ontology"]
            spec["required"].append(count)
            t = tx(r)
            t.revise_definition(typ, spec)
            t.commit(strict=True)
            self.assertNotIn(count, r.revision(typ, 1).data["ontology"]["required"])
            self.assertEqual(r.get(a).number, 2)

    def test_reference_predicate_vocabulary_and_absence(self):
        with OntologyRecord() as r:
            t = tx(r)
            topic_a = t.create("term")
            topic_b = t.create("term")
            vocab = t.vocabulary([topic_a])
            field = t.define_field("term", many=True, vocabulary=vocab)
            ref = t.define_field("reference", target_kind="entity")
            claim = t.define_type(fields=[field, ref])
            other = t.define_type()
            predicate = t.define_predicate(source_types=[claim], target_types=[claim])
            missing = str(uuid4())
            a = t.create(type_id=claim, properties={field: [topic_a, topic_b], ref: missing})
            b = t.create(type_id=other)
            relation = t.relate(a, predicate, b)
            t.commit()
            self.assertEqual(r.findings(a), {("outside-vocabulary", a, field, topic_b),
                                             ("unresolved-value", a, ref, missing)})
            self.assertEqual(r.findings(relation), {("inadmissible-target", relation, predicate, b)})
            t = tx(r)
            t.create(object_id=missing)
            t.revise_definition(vocab, {"members": [topic_a, topic_b]})
            t.revise(b, type_id=claim)
            t.commit(strict=True)
            self.assertFalse(r.findings())
            t = tx(r)
            t.withdraw(topic_a)
            t.commit()
            self.assertIn(("retired-value", a, field, topic_a), r.findings(a))
            self.assertIn((a, "term", field, topic_a), r.facts("ontology_assignment"))
            self.assertIn((a, predicate, b), r.facts("asserted_edge"))

    def test_standing_transitions_are_event_constraints(self):
        with OntologyRecord() as r:
            t = tx(r)
            a, b, c = [t.create("term") for _ in range(3)]
            v = t.vocabulary([a, b, c])
            typ = t.define_type(standing_vocabulary=v, transitions=[(a, b), (b, c)])
            e = t.create(type_id=typ, standing=a)
            t.commit(strict=True)
            t = tx(r)
            t.revise(e, standing=c)
            with self.assertRaises(ContractViolation):
                t.commit()
            self.assertEqual(r.head, 1)
            t = tx(r)
            t.revise(e, standing=b)
            t.commit(strict=True)
            spec = r.get(typ).data["ontology"]
            spec["transitions"] = []
            t = tx(r)
            t.revise_definition(typ, spec)
            t.commit(strict=True)
            self.assertEqual(r.get(e).data["standing"], b)
            self.assertFalse(r.findings(e))
            t = tx(r)
            t.revise(e, standing=c)
            with self.assertRaises(ContractViolation):
                t.commit()

    def test_partition_pinned_lineage_and_review(self):
        with OntologyRecord() as r:
            t = tx(r)
            old = t.define_type(code="OLD")
            a, b = [t.create(type_id=old) for _ in range(2)]
            rationale = t.fragment("Distinguish two senses.", authors=["researcher"])
            t.commit()
            t = tx(r)
            left = t.define_type(code="LEFT")
            right = t.define_type(code="RIGHT")
            event = t.transform("partition", [(old, 1)], [(left, 1), (right, 1)],
                                exhaustive=True, disjoint=True,
                                rationale=Selection(rationale, 1, ((0, 11),)))
            t.supersede(old, [left, right])
            t.commit()
            obligations = r.obligations(transformation=event)
            self.assertEqual({o.subject for o in obligations}, {a, b})
            self.assertEqual({o.axis for o in obligations}, {"type"})
            self.assertEqual(set(obligations[0].candidates), {(left, 1), (right, 1)})
            self.assertEqual(r.get(a).data["type_id"], old)
            self.assertEqual(r.lineage(old), {(old, event, "inputs", 1)})
            self.assertIn(("retired-type", a, old, old), r.findings(a))
            self.assertEqual(r.read_selection(Selection(*r.get(event).data["ontology"]["rationale"])),
                             ("Distinguish",))
            t = tx(r)
            t.revise(a, type_id=left)
            t.commit()
            self.assertFalse(r.obligations(subject=a))
            remaining, = r.obligations(subject=b)
            t = tx(r)
            decision = t.review_migration(remaining, disposition="retain",
                                          rationale="Historical usage remains appropriate.")
            t.commit()
            self.assertFalse(r.obligations(subject=b))
            # Review is not a claim of contract admissibility.
            self.assertIn(("retired-type", b, old, old), r.findings(b))
            t = tx(r)
            t.withdraw(decision)
            t.commit()
            self.assertTrue(r.obligations(subject=b))
            t = tx(r)
            t.restore(decision)
            t.commit()
            self.assertFalse(r.obligations(subject=b))
            t = tx(r)
            t.revise(b, code="B")
            t.commit()
            self.assertTrue(r.obligations(subject=b))
            self.assertEqual(r.get(decision).data["ontology"]["subject_revision"], 1)
            self.assertEqual(r.at(old, 1).data["successors"], [])

    def test_term_fusion_and_specialization_do_not_rewrite_assignments(self):
        with OntologyRecord() as r:
            t = tx(r)
            x, y = [t.create("term") for _ in range(2)]
            vocabulary = t.vocabulary([x, y])
            tags = t.define_field("term", many=True, vocabulary=vocabulary)
            a = t.create(properties={tags: [x, y]})
            base = t.define_type()
            b = t.create(type_id=base)
            t.commit()
            t = tx(r)
            merged = t.create("term")
            subtype = t.define_type()
            fusion = t.transform("fusion", [(x, 1), (y, 1)], [(merged, 1)])
            specialization = t.transform("specialization", [(base, 1)], [(subtype, 1)])
            t.revise_definition(vocabulary, {"members": [merged]})
            t.commit()
            self.assertEqual({o.concept for o in r.obligations(subject=a)}, {x, y})
            self.assertEqual({o.axis for o in r.obligations(subject=a)}, {"term"})
            self.assertTrue(all(o.candidates == ((merged, 1),) for o in r.obligations(subject=a)))
            self.assertFalse(r.obligations(transformation=specialization))
            self.assertEqual(r.get(b).data["type_id"], base)
            self.assertEqual(r.get(a).data["properties"][tags], [x, y])
            t = tx(r)
            t.revise(a, properties={tags: [merged]})
            t.commit(strict=True)
            self.assertFalse(r.obligations(transformation=fusion))

    def test_strict_policy_rolls_back_text_and_ontology(self):
        with OntologyRecord() as r:
            t = tx(r)
            f = t.define_field("string")
            typ = t.define_type(fields=[f], required=[f])
            t.commit()
            t = tx(r)
            material = t.fragment("candidate material", type_id=typ)
            with self.assertRaises(ContractViolation):
                t.commit(strict=True)
            self.assertEqual(r.head, 1)
            self.assertFalse(r.search("candidate"))
            self.assertIsNone(r.get(material))
            self.assertFalse(r.findings())

    def test_validation_and_durable_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ontology.db"
            with OntologyRecord(path) as r:
                t = tx(r)
                a = t.define_type()
                b = t.define_type()
                c = t.define_type()
                member = t.create(type_id=a)
                t.commit()
                for make in (
                    lambda t: t.transform("partition", [(a, 1)], [(b, 1)]),
                    lambda t: t.transform("partition", [(a, 99)], [(b, 1), (c, 1)]),
                    lambda t: t.transform("recomposition", [(a, 1)], [(a, 1)]),
                    lambda t: t.define_field("unknown"),
                    lambda t: t.vocabulary([a]),
                    lambda t: t.define_type(fields=[], required=[a]),
                    lambda t: t.revise_definition(member, {"members": []}),
                ):
                    bad = tx(r)
                    make(bad)
                    with self.assertRaises(InvalidMutation):
                        bad.commit()
                    self.assertEqual(r.head, 1)
                t = tx(r)
                event = t.transform("partition", [(a, 1)], [(b, 1), (c, 1)])
                t.commit()
                t = tx(r)
                t.withdraw(event)
                with self.assertRaises(InvalidMutation):
                    t.commit()
            with OntologyRecord(path) as r:
                self.assertEqual(r.head, 2)
                self.assertEqual(r.obligations(subject=member)[0].transformation, event)
                self.assertEqual(r.get(event).number, 1)
                self.assertEqual(r.commit_info(2).actor, "maintainer")
            with self.assertRaises(IncompatiblePlan):
                TextRecord(path)


if __name__ == "__main__":
    unittest.main()
