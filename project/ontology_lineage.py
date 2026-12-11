"""Human-facing ontology lineage projection; project-local, read-only."""
from html import escape
from luria_substrate import Selection
from luria_substrate.publication_templates import HTML


def e(value):
    return escape(str(value), quote=True)


def render_lineage(record, tx_link):
    """Native transformation events, exact pins and current review obligations.

    SVG nodes link to expandable, keyboard-accessible revision details.
    No graph inference, external JavaScript or duplicated ontology registry.
    """
    events = sorted((record.get(oid) for oid, kind in record.facts("identity")
                     if kind == "transformation"), key=lambda v: (v.commit, v.id))
    blocks = ['<h1>Ontology evolution</h1><p>Explore recorded transformations. Select a node to inspect its pinned definition, or expand the event below. Arrows connect participants to an event, not inferred equivalence.</p>']
    for v in events:
        d = v.data["ontology"]
        event = "event-" + v.id
        rows = max(len(d["inputs"]), len(d["outputs"]))
        height = max(100, rows * 62 + 20)
        center = height / 2
        svg = [f'<svg viewBox="0 0 840 {height}" width="100%" role="group" aria-label="{e(d["kind"])} transformation graph" xmlns="http://www.w3.org/2000/svg">']
        details = []
        for side, x in (("inputs", 12), ("outputs", 590)):
            refs = d[side]
            for i, (oid, rev) in enumerate(refs):
                p = record.revision(oid, rev)
                label = p.data["code"] or oid
                key = f"{event}-{side}-{i}"
                y = height * (i+1)/(len(refs)+1)
                start, end = ((250, 365) if side == "inputs" else (475, 590))
                sy, ey = ((y, center) if side == "inputs" else (center, y))
                svg.append(f'<path d="M{start} {sy} L{end-7} {ey}" stroke="currentColor" fill="none"/><path d="M{end-7} {ey-4} L{end} {ey} L{end-7} {ey+4}" fill="currentColor"/>')
                svg.append(f'<a href="#{key}" aria-label="Inspect {e(label)} revision {rev}"><rect x="{x}" y="{y-22}" width="238" height="44" rx="6" fill="none" stroke="currentColor"/><text x="{x+10}" y="{y+4}" font-size="13" fill="currentColor">{e(label[:28])}@{rev}</text></a>')
                import json
                details.append(f'<details id="{key}"><summary>{e(side)}: {e(label)}@{rev}</summary><p>Identity <code>{e(oid)}</code> · {tx_link(p.commit)}</p><pre>{e(json.dumps(p.data,indent=2,ensure_ascii=False))}</pre></details>')
        svg.append(f'<rect x="365" y="{center-22}" width="110" height="44" rx="6" fill="none" stroke="currentColor"/><text x="420" y="{center+4}" text-anchor="middle" font-size="13" fill="currentColor">{e(d["kind"])}</text></svg>')
        rationale = " ".join(record.read_selection(Selection(*d["rationale"]))) if d["rationale"] else "No recorded rationale."
        obligations = record.obligations(transformation=v.id)
        pending = "".join(f'<li>{e(o.subject)} · {e(o.axis)}</li>' for o in obligations)
        blocks.append(f'<section id="{event}"><h2>{e(d["kind"])} · {tx_link(v.commit)}</h2><p>{e(rationale)}</p>{"".join(svg)}<p>{len(obligations)} current migration obligations (type and term assignments only; zero is not evidence of complete predicate migration).</p><ul>{pending}</ul>{"".join(details)}<p><small>Event identity: {e(v.id)}</small></p></section>')
    if not events:
        blocks.append("<p>No native transformation events recorded.</p>")
    return HTML("".join(blocks))
