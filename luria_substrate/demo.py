"""Small executable example of incremental maintenance."""
from .graph import open_graph


def main():
    with open_graph() as db:
        facts = {
            ("type", ("C1", "CLAIM")),
            ("type", ("C2", "CLAIM")),
            ("type", ("A1", "ARG")),
            ("edge", ("A1", "concludes", "C1")),
            ("edge", ("A1", "rests_on", "C2")),
            ("line", ("C1", "left")),
            ("line", ("C2", "right")),
        }
        initial = db.apply(added=facts, actor="demo", reason="introduce argument")
        print(initial)
        print("derived edges:", sorted(db.facts("argued_from")))
        print("chain:", sorted(db.facts("chain")))
        changed = db.apply(added={("standing", ("A1", "Rejected"))},
                           actor="demo", reason="reject argument")
        print(changed)
        print("derived edges:", sorted(db.facts("argued_from")))
        print("chain:", sorted(db.facts("chain")))


if __name__ == "__main__":
    main()
