"""Native documentation specifications and explicit review baselines.

A publication view realizes the document. A separate reliance view follows
the document and independently authored premises solely to track review
freshness. Capturing that view is an explicit, immutable review event; its
concatenated text is evidence, not the published document.
"""
from __future__ import annotations

from dataclasses import dataclass

from .journal import JournalError
from .native import InvalidMutation
from .realization import Segment

TYPE = "DOCUMENTATION"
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


def document_ids(record):
    typ = record.resolve(TYPE)
    if typ is None:
        return ()
    return tuple(sorted(oid for _, oid in record.lookup("type_members", (typ,))))


def code(record, oid):
    obj = record.get(oid)
    return (obj.data["code"] or oid) if obj else oid


def specification(record, oid):
    doc = record.get(oid)
    if doc is None or doc.kind != "composition" or doc.data["withdrawn"] or doc.data["type_id"] != record.resolve(TYPE):
        raise JournalError("expected live documentation composition")
    if not doc.data["code"]:
        raise JournalError("documentation requires a public code")
    props = doc.data["properties"]
    views = []
    for field in (PUBLICATION, RELIANCE):
        ident = props.get(record.resolve(field))
        if not isinstance(ident, str):
            raise JournalError(f"{code(record, oid)}: missing {field}")
        try:
            v = record.get(ident)
        except (InvalidMutation, ValueError) as exc:
            raise JournalError("invalid documentation view identity") from exc
        if v is None or v.kind != "view":
            raise JournalError("documentation specification must refer to native views")
        views.append(v)
    publication, reliance = views
    if publication.id == reliance.id:
        raise JournalError("publication and review views must be distinct")
    segments = [Segment(*row) for row in reliance.data["realization"]["segments"]]
    if (not segments or segments[0].target != oid or
            any(s.mode != "follow" for s in segments) or
            len({s.target for s in segments}) != len(segments)):
        raise JournalError("review view must follow document first and distinct direct premises")
    for segment in segments[1:]:
        premise = record.get(segment.target)
        if premise is None or premise.kind != "composition" or premise.id in document_ids(record):
            raise JournalError("review premise must be a non-document composition")
    # Ensure the published document follows the authored body, rather than
    # quietly publishing an unrelated view. Other segments may transclude.
    publication_segments = [Segment(*row) for row in publication.data["realization"]["segments"]]
    if not publication_segments or publication_segments[0].target != oid or publication_segments[0].mode != "follow":
        raise JournalError("publication view must follow its document first")
    return doc, publication, reliance, tuple(s.target for s in segments[1:])


def validate_documents(record):
    review_views = set()
    for oid in document_ids(record):
        _, _, reliance, _ = specification(record, oid)
        if reliance.id in review_views:
            raise JournalError("documentation review views cannot be shared")
        review_views.add(reliance.id)


def _baseline(record, review_view):
    candidates = []
    for oid, kind in record.facts("identity"):
        if kind != "composition":
            continue
        v = record.get(oid)
        m = v.data.get("realization")
        if (m and m["view"] == review_view and
                v.data["code"] == f"{REVIEW_PREFIX}{review_view}-{m['base_commit']}"):
            candidates.append(v)
    return max(candidates, key=lambda v: (v.commit, v.id), default=None)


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

    def metadata(self):
        return {k: v for k, v in self.__dict__.items() if k != "text"}


def inspect(record, oid):
    """Read maintained freshness; explain direct changes from pinned history."""
    with record.snapshot():
        doc, pub, review, premises = specification(record, oid)
        baseline = _baseline(record, review.id)
        current = record.preview(review.id)
        preview = record.preview(pub.id)
        tracked = (oid, *premises)
        dependencies = tuple({"id": x, "code": code(record, x),
                              "revision": record.get(x).number} for x in tracked)
        changes = []
        old = {}
        if baseline:
            manifest = record.capture_manifest(baseline.id)["manifest"]
            revisions = dict(manifest["revisions"])
            old_view = record.revision(review.id, revisions[review.id])
            old_ids = [s[1] for s in old_view.data["realization"]["segments"]]
            old = {x: revisions[x] for x in old_ids}
            for x in sorted(set(old) | set(tracked)):
                now = record.get(x).number if x in tracked else None
                if old.get(x) != now:
                    changes.append({"id": x, "code": code(record, x),
                                    "before": old.get(x), "after": now})
            if revisions[review.id] != review.number:
                changes.append({"id": review.id, "code": code(record, review.id),
                                "before": revisions[review.id], "after": review.number})
        retired = [x for x in premises if record.get(x).data["withdrawn"] or record.get(x).data["successors"]]
        status = ("blocked" if retired or current.status != "ok" or preview.status != "ok" else
                  record.freshness(baseline.id) if baseline else "unreviewed")
        return Document(oid, doc.data["code"], doc.number, pub.id, review.id, status,
                        baseline.id if baseline else None, baseline.commit if baseline else None,
                        tuple(changes), dependencies, preview.text if preview.status == "ok" else None,
                        {"status": preview.status, "digest": preview.digest,
                         "manifest": preview.manifest if preview.status == "ok" else preview.data},
                        current.digest)


def review_document(journal, oid, *, actor, reason, expected_head):
    """Review existing committed material, never auto-review on regeneration."""
    r = journal.record
    with r.snapshot() as head:
        if head != expected_head:
            from .kernel import StaleHead
            raise StaleHead(f"expected {expected_head}, found {head}")
        info = inspect(r, oid)
        if info.status == "blocked":
            raise JournalError("blocked documentation cannot be reviewed")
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
             "Direct reliance: " + ", ".join(f"{d['code']}@{d['revision']}" for d in info.dependencies[1:])]
    if info.changes:
        lines += ["Changed inputs:"] + [
            f"- {d['code']}: {d['before'] if d['before'] is not None else 'absent'} -> "
            f"{d['after'] if d['after'] is not None else 'absent'}" for d in info.changes]
    if info.status != "fresh":
        lines.append("Review required; this is not current governing instruction.")
    return "\n".join(lines) + "\n\n" + (info.text if info.text is not None else "[Publication blocked; no current text available.]") + "\n"
