"""Research for #119. Only the fixed point varies. No change to stored queries."""
from contextlib import closing
import json
import sqlite3


def worklist(root, neighbors):
    seen = {root}
    pending = [root]
    while pending:
        for target in neighbors(pending.pop()):
            if target not in seen:
                seen.add(target)
                pending.append(target)
    return seen


def cte(root, neighbors):
    # Keep the Store opaque. The scratch connection holds no copy of the graph.
    with closing(sqlite3.connect(":memory:")) as db:
        db.create_function("neighbors", 1, lambda x: json.dumps(neighbors(x)))
        return {x for x, in db.execute("""
            WITH RECURSIVE reach(id) AS (
                VALUES (?)
                UNION
                SELECT j.value FROM reach r, json_each(neighbors(r.id)) j
            )
            SELECT id FROM reach
        """, (root,))}


def clingo_ground(root, neighbors):
    import clingo

    class Context:
        def adjacent(self, source):
            return [clingo.String(x) for x in neighbors(source.string)]

    # Positive, ground facts only. There is no choice, negation or model search.
    ctl = clingo.Control()
    ctl.add("base", ["start"], "reach(start). reach(@adjacent(X)) :- reach(X).")
    ctl.ground([("base", [clingo.String(root)])], context=Context())
    result = set()
    for atom in ctl.symbolic_atoms.by_signature("reach", 1):
        if not atom.is_fact:
            raise ValueError("expected a ground fact")
        result.add(atom.symbol.arguments[0].string)
    return result


ENGINES = (worklist, cte, clingo_ground)
READS = ("ontology_live_of", "incoming", "outgoing", "type_members")


def select(reader, engine, root, predicate, direction, recursive):
    """Strict descendants/ancestors. Return None for a blocked selector."""
    def live(oid, kind):
        return (oid, kind) in reader.lookup("ontology_live_of", (oid,))

    if not live(root, "type") or not live(predicate, "predicate"):
        return None

    def adjacent(source):
        if direction == "incoming":
            targets = (s for s, _, _ in reader.lookup("incoming", (predicate, source)))
        elif direction == "outgoing":
            targets = (t for _, _, t in reader.lookup("outgoing", (source, predicate)))
        else:
            raise ValueError(direction)
        return [x for x in targets if live(x, "type")]

    # One hop has no fixed point to delegate.
    types = (engine(root, adjacent) if recursive else set(adjacent(root))) - {root}
    members = {m for typ in types for _, m in reader.lookup("type_members", (typ,))}
    return sorted(types), sorted(members)
