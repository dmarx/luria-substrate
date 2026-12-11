"""Test exact protocol pins and review scope without modifying real evidence."""
import unittest

from luria_substrate import Placement
from luria_substrate.realization import RealizationRecord
from luria_substrate.journal import JournalError
from luria_substrate.experimental_protocol import install, validate_protocols, impact


class ProtocolTests(unittest.TestCase):
    def test_revision_discrimination(self):
        with RealizationRecord() as r:
            def tx():
                return r.transaction(actor="test", reason="protocol fixture")
            def compose(t, code, typ, body, **kwargs):
                f = t.fragment(body)
                return t.composition([Placement.slice(f, 0, len(body))],
                                     code=code, type_id=typ, **kwargs)
            t = tx()
            obs_type = t.define_type(code="OBSERVATION")
            t.commit()
            t = tx()
            schema = install(t, r)
            t.commit()
            t = tx()
            protocol = compose(t, "PROTO-FIXTURE", schema["protocol"], "Initial design")
            other = compose(t, "PROTO-OTHER", schema["protocol"], "Other design")
            t.commit()

            def experiment(t, code, pin):
                oid = compose(t, code, schema["experiment"], "Execution",
                              properties={schema["pin"]: list(pin), schema["run"]: {
                                  "source": "fixture", "code_ref": "fixture",
                                  "parameters": {}, "registration": "retrospective",
                                  "departures": []}})
                t.relate(oid, schema["uses"], pin[0])
                return oid

            t = tx()
            a = experiment(t, "EXP-A", (protocol, 1))
            unrelated = experiment(t, "EXP-OTHER", (other, 1))
            t.commit()
            t = tx()
            body = "Balanced design"
            f = t.fragment(body)
            t.revise_composition(protocol, [Placement.slice(f, 0, len(body))])
            t.commit()
            t = tx()
            b = experiment(t, "EXP-B", (protocol, 2))
            o1 = compose(t, "OBS-A", obs_type, "Initial interpretation")
            o2 = compose(t, "OBS-B", obs_type, "Replication interpretation")
            both = compose(t, "OBS-BOTH", obs_type, "Joint interpretation")
            for o, e in ((o1, a), (o2, b), (both, a), (both, b)):
                t.relate(o, schema["reports"], e)
            t.commit()
            t = tx()
            defect = compose(t, "DEFECT-FIXTURE", schema["defect"], "Simulated defect",
                             properties={schema["pin"]: [protocol, 1],
                                         schema["reason"]: "Simulated order confounding"})
            t.relate(defect, schema["affects"], protocol)
            t.commit()
            validate_protocols(r)
            result = impact(r, defect)
            self.assertEqual(result["experiments"], [a])
            self.assertEqual(set(result["observations"]), {o1, both})
            self.assertNotIn(unrelated, result["experiments"])
            self.assertNotIn(b, result["experiments"])
            self.assertEqual(r.realize(a).text, "Execution")
            self.assertFalse(r.get(o1).data["withdrawn"])
            # Counterfeit: silently replace the historical pin by a new revision.
            t = tx()
            props = dict(r.get(a).data["properties"])
            props[schema["pin"]] = [protocol, 2]
            t.revise(a, properties=props)
            t.commit()
            with self.assertRaisesRegex(JournalError, "cannot be rewritten"):
                validate_protocols(r)


if __name__ == "__main__":
    unittest.main()
