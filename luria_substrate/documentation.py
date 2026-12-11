"""Native document/passage publication and compositional review freshness.

Publication views follow authored material. Reliance views capture explicit
semantic premises and, for composed artifacts, the publication view and
each included passage's reliance view. The existing maintained realization
plan tracks the whole nested manifest. Child review state is checked
separately; refreshing a child does not acknowledge a stale parent.
"""
from __future__ import annotations

from dataclasses import dataclass

from .journal import JournalError
from .native import InvalidMutation
from .realization import Segment
from .query_expression import binding_types

TYPE = "DOCUMENTATION"
PASSAGE = "DOCUMENTATION-PASSAGE"
PUBLICATION = "documentation-publication-view"
RELIANCE = "documentation-reliance-view"
REVIEW_PREFIX = "DOC-REVIEW-"


def install(tx):
    """Create the opt-in project ontology; no new evaluator plan required."""
    publication = tx.define_field("json", code=PUBLICATION)
    reliance = tx.define_field("json", code=RELIANCE)
    typ = tx.define_type(code=TYPE, fields=[publication, reliance],
                         required=[publication, reliance], closed=True)
    return typ, publication, reliance


def install_passages(tx, record):
    fields = [record.resolve(PUBLICATION), record.resolve(RELIANCE)]
    if None in fields:
        raise JournalError("install documentation before passages")
    return tx.define_type(code=PASSAGE, fields=fields, required=fields, closed=True)


def _typed_ids(record, name):
    typ = record.resolve(name)
    if typ is None:
        return ()
    # Include retired artifacts so downstream users can explain blocked
    # dependencies, rather than quietly losing their target identities.
    return tuple(sorted(oid for oid, _ in record.facts("identity")
                        if record.get(oid).data["type_id"] == typ))


def document_ids(record):
    return _typed_ids(record, TYPE)


def passage_ids(record):
    return _typed_ids(record, PASSAGE)


def artifact_ids(record):
    return document_ids(record) + passage_ids(record)


def code(record, oid):
    obj = record.get(oid)
    return (obj.data["code"] or oid) if obj else oid


@dataclass(frozen=True)
class Specification:
    doc: object
    publication: object
    reliance: object
    premises: tuple[str, ...]
    children: tuple[str, ...]
    kind: str


def _views(record, oid):
    d = record.get(oid)
    if d is None or d.kind != "composition" or d.data["type_id"] not in {
            record.resolve(TYPE), record.resolve(PASSAGE)} - {None}:
        raise JournalError("expected documentation or passage composition")
    if not d.data["code"] and not d.data["withdrawn"]:
        raise JournalError("documentation requires a public code")
    views = []
    for field in (PUBLICATION, RELIANCE):
        ident = d.data["properties"].get(record.resolve(field))
        if not isinstance(ident, str):
            raise JournalError(f"{code(record, oid)}: missing {field}")
        try:
            v = record.get(ident)
        except (InvalidMutation, ValueError) as exc:
            raise JournalError("invalid documentation view identity") from exc
        if v is None or v.kind != "view":
            raise JournalError("documentation specification must refer to native views")
        views.append(v)
    return d, *views


def specifications(record):
    """Validate direct composition edges; no implicit semantic dependencies.

    Only a followed, registered passage publication view means live passage
    reuse. Pinned material is historical, not live reliance. General nested
    views/query selections can be added later with explicit review semantics.
    Queries over non-artifact material are allowed.
    """
    raw = {oid: _views(record, oid) for oid in artifact_ids(record)}
    all_views = [v.id for _, p, q in raw.values() for v in (p, q)]
    if len(set(all_views)) != len(all_views):
        raise JournalError("publication/review views cannot be shared between artifacts")
    passages = set(passage_ids(record))
    pub_owner = {p.id: oid for oid, (_, p, _) in raw.items() if oid in passages}
    specs = {}
    for oid, (d, pub, review) in raw.items():
        pseg = [Segment(*row) for row in pub.data["realization"]["segments"]]
        rseg = [Segment(*row) for row in review.data["realization"]["segments"]]
        if not pseg or pseg[0].target != oid or pseg[0].mode != "follow":
            raise JournalError("publication view must follow its own authored body first")
        children = []
        for s in pseg[1:]:
            target = record.get(s.target)
            if s.mode == "follow" and target.kind == "view":
                if s.target not in pub_owner:
                    raise JournalError("nested publication must follow registered passage publication")
                children.append(pub_owner[s.target])
            elif s.mode == "follow" and s.target in raw:
                raise JournalError("follow an artifact's publication view, not its bare body")
            elif s.mode == "query":
                # A blocked query may later resume; never silently incorporate
                # reviewable artifacts without their independent review state.
                try:
                    candidates = binding_types(record, target.id)
                except InvalidMutation as exc:
                    raise JournalError("unknown documentation query candidate domain") from exc
                if candidates & {record.resolve(TYPE), record.resolve(PASSAGE)}:
                    raise JournalError("query cannot select reviewable artifacts in this pilot")
        children = tuple(dict.fromkeys(children))
        if (not rseg or rseg[0].target != oid or any(s.mode != "follow" for s in rseg)
                or len({s.target for s in rseg}) != len(rseg)):
            raise JournalError("review view must follow document first and distinct inputs")
        expected = {pub.id, *(raw[x][2].id for x in children)}
        review_targets = {s.target for s in rseg[1:]}
        # Existing body-only DOC-ROADMAP has a legacy direct baseline. All
        # composed views must capture their own publication and child reliance.
        if len(pseg) > 1 or oid in passages:
            if not expected <= review_targets:
                raise JournalError("composed review must follow publication and included passage reliance views")
        premises = []
        for s in rseg[1:]:
            if s.target in expected:
                continue
            premise = record.get(s.target)
            if premise is None or premise.kind != "composition" or s.target in raw:
                raise JournalError("review premise must be a non-artifact composition")
            premises.append(s.target)
        specs[oid] = Specification(d, pub, review, tuple(premises), children,
                                  "passage" if oid in passages else "document")
    # Native view cycle validation covers live transclusions; this check also
    # rejects cycles hidden by a withdrawn intermediate.
    def visit(oid, stack):
        if oid in stack or len(stack) >= 64:
            raise JournalError("cyclic or too-deep passage inclusion")
        for child in specs[oid].children:
            visit(child, (*stack, oid))
    for oid in specs:
        visit(oid, ())
    return specs


def specification(record, oid):
    s = specifications(record).get(oid)
    if s is None:
        raise JournalError("unknown documentation identity")
    return s.doc, s.publication, s.reliance, s.premises


def validate_documents(record):
    specifications(record)


def _baselines(record):
    result = {}
    for oid, kind in record.facts("identity"):
        if kind != "composition":
            continue
        v = record.get(oid)
        m = v.data.get("realization")
        if m and v.data["code"] == f"{REVIEW_PREFIX}{m['view']}-{m['base_commit']}":
            old = result.get(m["view"])
            if old is None or (v.commit, v.id) > (old.commit, old.id):
                result[m["view"]] = v
    return result


@dataclass(frozen=True)
class Document:
    id: str
    code: str
    revision: int
    publication_view: str
    review_view: str
    status: str
    baseline: str | None
    baseline_commit: int | None
    changes: tuple[dict, ...]
    dependencies: tuple[dict, ...]
    text: str | None
    publication_manifest: dict
    review_digest: str
    kind: str
    children: tuple[dict, ...]
    own_status: str
    blockers: tuple[str, ...]
    justifications: tuple[dict, ...]

    def metadata(self):
        return {k: v for k, v in self.__dict__.items() if k != "text"}


def _revision_sets(record, manifest):
    out = {}
    for oid, number in manifest["revisions"]:
        if record.get(oid).kind != "fragment":
            out.setdefault(oid, set()).add(number)
    return out


def _numbers(values):
    values = sorted(values)
    return None if not values else values[0] if len(values) == 1 else values


def inspect_all(record):
    """Read one coherent source; memoize DAG traversal and baseline lookup."""
    with record.snapshot():
        specs = specifications(record)
        baselines = _baselines(record)
        result = {}
        def get(oid):
            if oid in result:
                return result[oid]
            spec = specs[oid]
            doc, pub, review = spec.doc, spec.publication, spec.reliance
            children = [get(x) for x in spec.children]
            baseline = baselines.get(review.id)
            current = record.preview(review.id)
            preview = record.preview(pub.id)
            tracked = {oid: "body"}
            tracked.update((x, "premise") for x in spec.premises)
            for child in children:
                tracked[child.id] = "passage"
                for dep in child.dependencies[1:]:
                    tracked.setdefault(dep["id"], "transitive")
            dependencies = tuple({"id": x, "code": code(record, x), "revision": record.get(x).number,
                                  "role": role} for x, role in tracked.items())
            changes = []
            if baseline:
                historical = record.capture_manifest(baseline.id)["manifest"]
                old = _revision_sets(record, historical)
                if current.status == "ok":
                    new = _revision_sets(record, current.manifest)
                else:
                    # Blocked native previews have errors rather than a partial
                    # manifest. Report known direct/transitive revisions only.
                    new = {x: {record.get(x).number} for x in tracked}
                    new[review.id] = {review.number}
                for x in sorted(set(old) | set(new)):
                    if old.get(x, set()) != new.get(x, set()):
                        changes.append({"id": x, "code": code(record, x),
                                        "before": _numbers(old.get(x, ())), "after": _numbers(new.get(x, ()))})
            from .justification import for_target
            justifications = for_target(record, oid)
            blockers = []
            for x in (oid, *spec.premises):
                v = record.get(x)
                if v.data["withdrawn"] or v.data["successors"]:
                    blockers.append(f"{code(record, x)} is withdrawn or superseded")
            for p in (current, preview):
                if p.status != "ok":
                    blockers.extend(p.data.get("errors", ()))
            blockers.extend(f"{a['code']}: justification blocked" for a in justifications if a["status"] == "blocked")
            own = ("blocked" if blockers else
                   record.freshness(baseline.id) if baseline else "unreviewed")
            for child in children:
                if child.status == "blocked":
                    blockers.append(f"{child.code} is blocked")
            status = ("blocked" if blockers else
                      "stale" if (any(c.status != "fresh" for c in children) or
                                  any(a["status"] != "current" for a in justifications)) and own == "fresh" else own)
            result[oid] = Document(oid, code(record, oid), doc.number, pub.id, review.id, status,
                        baseline.id if baseline else None, baseline.commit if baseline else None,
                        tuple(changes), dependencies, preview.text if preview.status == "ok" else None,
                        {"status": preview.status, "digest": preview.digest,
                         "manifest": preview.manifest if preview.status == "ok" else preview.data},
                        current.digest, spec.kind,
                        tuple({"id": c.id, "code": c.code, "status": c.status, "revision": c.revision}
                              for c in children), own, tuple(dict.fromkeys(blockers)), justifications)
            return result[oid]
        return {oid: get(oid) for oid in specs}


def inspect(record, oid):
    all_docs = inspect_all(record)
    if oid not in all_docs:
        raise JournalError("unknown documentation identity")
    return all_docs[oid]


def review_document(journal, oid, *, actor, reason, expected_head):
    """Review existing committed material; child review must precede parent."""
    r = journal.record
    with r.snapshot() as head:
        if head != expected_head:
            from .kernel import StaleHead
            raise StaleHead(f"expected {expected_head}, found {head}")
        info = inspect(r, oid)
        if info.status == "blocked":
            raise JournalError("blocked documentation cannot be reviewed")
        if any(c["status"] != "fresh" for c in info.children):
            raise JournalError("review included passages before reviewing parent")
        if any(a["status"] != "current" for a in info.justifications):
            raise JournalError("review span justifications before reviewing document")
        if info.status == "fresh":
            raise JournalError("documentation already reviewed at this dependency state")
        tx = r.transaction(actor=actor, reason=reason, expected_head=head)
        tx.capture(info.review_view, code=f"{REVIEW_PREFIX}{info.review_view}-{head}")
    return journal.append(tx)


def markdown(info):
    """Common human/agent text; review state is separate from authored prose."""
    lines = [f"Documentation: {info.code} (revision {info.revision})",
             f"Review status: {info.status}",
             f"Review recorded at transaction: {info.baseline_commit if info.baseline_commit is not None else 'none'}",
             "Direct reliance: " + ", ".join(f"{d['code']}@{d['revision']}" for d in info.dependencies[1:] if d["role"] == "premise")]
    if info.children:
        lines += ["Included passages:"] + [f"- {c['code']}@{c['revision']}: {c['status']}" for c in info.children]
    if info.changes:
        lines += ["Changed inputs:"] + [
            f"- {d['code']}: {d['before'] if d['before'] is not None else 'absent'} -> "
            f"{d['after'] if d['after'] is not None else 'absent'}" for d in info.changes]
    if info.blockers:
        lines += ["Blocked inputs:"] + [f"- {b}" for b in info.blockers]
    if info.justifications:
        lines += ["Span justifications:"]
        for a in info.justifications:
            lines += [f"- {a['code']}@{a['revision']} [{a['status']}; anchor {a['anchor_status']}] (body revision {a['anchor'][1]})",
                      "  Quoted span: " + " … ".join(a["quote"]),
                      "  Rationale: " + a["rationale"],
                      "  Premises: " + ", ".join(f"{p['code']}@{p['revision']} [{p['status']}; current {p['current_revision']}]" for p in a["premises"])]
    if info.status != "fresh":
        lines.append("Review required; this is not current governing instruction.")
    return "\n".join(lines) + "\n\n" + (info.text if info.text is not None else "[Publication blocked; no current text available.]") + "\n"
