"""Read and contribute to substrate's own native collaboration record."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .journal import Journal, JournalError
from .text import Placement
from .documentation import document_ids, inspect as inspect_document, markdown, review_document, validate_documents
from .publication import publication_catalog
from project.publication import publish

GOVERNING = ("PRINCIPLE", "GUIDELINE", "DECISION")
ENTRY_TYPES = GOVERNING + ("OBSERVATION", "QUESTION")
STANDINGS = ("Active", "Proposed", "Deferred", "Superseded", "Rejected")


def resolve(record, code):
    oid = record.resolve(code)
    if oid is None:
        raise JournalError(f"unknown code: {code}")
    return oid


def _members(record, name):
    typ = resolve(record, name)
    return {oid for _, oid in record.lookup("type_members", (typ,))}


def check(record):
    """Project publication policy. Findings remain distinct from enforcement."""
    failures = []
    for row in sorted(record.findings()):
        failures.append(f"contract: {row}")
    for kind in ENTRY_TYPES:
        for oid in sorted(_members(record, kind)):
            rev = record.get(oid)
            code = rev.data["code"] or oid
            if rev.kind != "composition" or not rev.data["code"]:
                failures.append(f"{code}: entry requires coded composition")
                continue
            body = record.realize(oid).text
            if not body.startswith("\n## ") or not body.strip():
                failures.append(f"{code}: entry needs a readable section heading")
            standing = rev.data["standing"]
            props = rev.data["properties"]
            if standing in (resolve(record, "Proposed"), resolve(record, "Deferred")):
                condition = props.get(resolve(record, "promotion-condition"))
                if type(condition) is not str or not condition.strip():
                    failures.append(f"{code}: provisional entry needs promotion-condition")
            if kind in GOVERNING:
                links = set()
                for pred in ("origin", "evidence"):
                    links |= record.lookup("outgoing", (oid, resolve(record, pred)))
                if not links:
                    failures.append(f"{code}: governing entry needs origin or evidence")
                if standing == resolve(record, "Active"):
                    for _, _, target in record.lookup("outgoing", (oid, resolve(record, "depends-on"))):
                        premise = record.get(target)
                        if premise.data["withdrawn"] or premise.data["standing"] != standing:
                            failures.append(f"{code}: active policy relies on non-active premise "
                                            f"{premise.data['code'] or target}")
    for code, kinds, statuses in (
        ("WORKING-CONTEXT", GOVERNING, ("Active",)),
        ("OPEN-PROPOSALS", ENTRY_TYPES, ("Proposed", "Deferred")),
    ):
        preview = record.preview(resolve(record, code))
        if preview.status != "ok":
            failures.append(f"{code}: required view is blocked")
            continue
        expected = {oid for kind in kinds for oid in _members(record, kind)
                    if record.get(oid).data["standing"] in {resolve(record, s) for s in statuses}}
        members = [oid for query in preview.manifest["queries"].values()
                   for oid in query["members"]]
        if set(members) != expected or len(members) != len(expected):
            failures.append(f"{code}: query membership differs from governing standing/type")
    validate_documents(record)
    from .publication_profiles import validate_profiles
    validate_profiles(record)
    from project.style_guide import validate_style_guide
    validate_style_guide(record)
    from .justification import validate_justifications
    validate_justifications(record)
    from .experimental_protocol import validate_protocols
    validate_protocols(record)
    from .requirements import validate_requirements
    validate_requirements(record)
    from .commitments import validate_commitments
    validate_commitments(record)
    if failures:
        raise JournalError("\n".join(failures))


def title(record, oid):
    body = record.realize(oid).text
    return body.lstrip().splitlines()[0].removeprefix("## ")


def describe(record, oid):
    rev = record.get(oid)
    data = rev.data
    standing = record.get(data["standing"]).data["code"] if data["standing"] else "-"
    lifecycle = " / withdrawn" if data["withdrawn"] else ""
    print(f"{data['code'] or oid} [{standing}{lifecycle}] revision {rev.number}")
    for successor in data["successors"]:
        print("successor:", record.get(successor).data["code"] or successor)
    if rev.kind == "composition":
        print(record.realize(oid).text.strip())
    else:
        print(json.dumps(data, indent=2))
    for pred in ("origin", "evidence", "depends-on"):
        for _, _, target in sorted(record.lookup("outgoing", (oid, resolve(record, pred)))):
            obj = record.get(target)
            locator = obj.data["properties"].get(resolve(record, "source-locator"))
            print(f"{pred}: {obj.data['code'] or target}" + (f" — {locator}" if locator else ""))
    condition = data["properties"].get(resolve(record, "promotion-condition"))
    if condition:
        print(f"Promotion condition: {condition}")


def propose(journal, args):
    r = journal.record
    code = args.code
    if r.resolve(code) is not None:
        raise JournalError(f"code already exists: {code}; revise rather than replace it")
    body = Path(args.body).read_text(encoding="utf-8") if args.body != "-" else sys.stdin.read()
    if not body.strip() or not args.title.strip() or "\n" in args.title:
        raise JournalError("entry needs title and body")
    text = f"\n## {args.title.strip()}\n\n{body.strip()}\n"
    tx = r.transaction(actor=args.actor, reason=args.reason)
    fragment = tx.fragment(text)
    entry = tx.composition([Placement.slice(fragment, 0, len(text))], code=code,
                           type_id=resolve(r, args.kind), standing=resolve(r, "Proposed"),
                           properties={resolve(r, "promotion-condition"): args.when})
    for pred, values in (("origin", args.origin), ("evidence", args.evidence),
                         ("depends-on", args.depends_on)):
        for target in values:
            tx.relate(entry, resolve(r, pred), resolve(r, target))
    result = journal.append(tx)
    print(f"Filed {code} at native commit {result.revision} (Proposed)")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal", type=Path, default=Path("record/transactions"))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check")
    sub.add_parser("publications")
    command = sub.add_parser("publish", help="realize and deliver a publication")
    command.add_argument("code", help="publication code (see publications)")
    command.add_argument("--format", action="append", choices=("text", "html", "arrow", "parquet"),
                         help="repeat to select multiple formats; default: configured formats")
    destination = command.add_mutually_exclusive_group(required=True)
    destination.add_argument("--stdout", action="store_true", help="emit one text or standalone HTML artifact")
    destination.add_argument("--output", type=Path, help="fresh directory with verified manifest")
    command.add_argument("--source-ref", default="main")
    command.add_argument("--config", type=Path, help="project presentation TOML (default: checkout configuration)")
    command.add_argument("--template", action="append", default=[], metavar="ROLE=PATH", help="override a mapped template relative to config root")
    sub.add_parser("list")
    sub.add_parser("commitments", help="discover general and specialized commitments without conflating standing with fulfillment")
    requirement = sub.add_parser("requirement", help="inspect commitment and satisfaction evidence separately")
    requirement.add_argument("code")
    impact = sub.add_parser("protocol-impact", help="list executions and observations affected by a protocol defect")
    impact.add_argument("code")
    document = sub.add_parser("document")
    document.add_argument("code")
    review_doc = sub.add_parser("review-document")
    review_doc.add_argument("code")
    review_doc.add_argument("--actor", required=True)
    review_doc.add_argument("--reason", required=True)
    review_doc.add_argument("--expected-head", type=int, required=True)
    verify = sub.add_parser("verify-publication")
    verify.add_argument("destination", type=Path)
    show = sub.add_parser("show")
    show.add_argument("code")
    search = sub.add_parser("search")
    search.add_argument("query")
    build = sub.add_parser("materialize")
    build.add_argument("destination", type=Path)
    p = sub.add_parser("propose")
    p.add_argument("kind", choices=ENTRY_TYPES)
    p.add_argument("code")
    p.add_argument("--title", required=True)
    p.add_argument("--body", required=True, help="UTF-8 file or - for stdin")
    p.add_argument("--when", required=True, help="condition for promotion")
    p.add_argument("--actor", required=True)
    p.add_argument("--reason", required=True)
    p.add_argument("--origin", action="append", default=[])
    p.add_argument("--evidence", action="append", default=[])
    p.add_argument("--depends-on", action="append", default=[])
    args = parser.parse_args(argv)
    if args.command == "publish":
        try:
            result = publish(args.journal, args.code, formats=args.format,
                             destination=args.output, stdout=args.stdout, source_ref=args.source_ref,
                             config=args.config, overrides=args.template)
        except (JournalError, ValueError, OSError, KeyError) as exc:
            parser.error(str(exc))
        if args.stdout:
            sys.stdout.write(result)
        return
    if args.command == "verify-publication":
        from .publication import verify_bundle
        m = verify_bundle(args.destination)
        print(json.dumps({"head": m["head"], "outputs": len(m["outputs"]), "verified": True}))
        return
    with Journal(args.journal, validate=check) as journal:
        r = journal.record
        if args.command == "check":
            if not r.head:
                raise JournalError("project record is empty")
            for code in ("WORKING-CONTEXT", "OPEN-PROPOSALS"):
                if r.preview(resolve(r, code)).status != "ok":
                    raise JournalError(f"blocked required view: {code}")
            print(json.dumps({"head": r.head, "journal_digest": journal.digest,
                              "identities": len(r.facts("identity")),
                              "contract_findings": len(r.findings()),
                              "migration_obligations": len(r.obligations())}))
        elif args.command == "publications":
            for code, purpose, formats in publication_catalog(r):
                print(f"{code}: {purpose} [{', '.join(formats)}]")
        elif args.command == "document":
            print(markdown(inspect_document(r, resolve(r, args.code))), end="")
        elif args.command == "review-document":
            result = review_document(journal, resolve(r, args.code), actor=args.actor,
                                     reason=args.reason, expected_head=args.expected_head)
            print(f"Reviewed documentation at native commit {result.revision}")
        elif args.command == "commitments":
            from .commitments import inventory
            print(json.dumps(inventory(r), indent=2))
        elif args.command == "requirement":
            from .requirements import inspect
            result = inspect(r, resolve(r, args.code))
            result["goals"] = [r.get(oid).data["code"] for oid in result["goals"]]
            print(json.dumps(result, indent=2))
        elif args.command == "protocol-impact":
            from .experimental_protocol import impact
            result = impact(r, resolve(r, args.code))
            for key in ("experiments", "observations"):
                result[key] = [r.get(oid).data["code"] for oid in result[key]]
            print(json.dumps(result, indent=2))
        elif args.command == "list":
            for kind in ENTRY_TYPES:
                print(kind)
                for oid in sorted(_members(r, kind), key=lambda v: r.get(v).data["code"]):
                    data = r.get(oid).data
                    standing = r.get(data["standing"]).data["code"] if data["standing"] else "-"
                    print(f"  {data['code']} [{standing}] {title(r, oid)}")
        elif args.command == "show":
            describe(r, resolve(r, args.code))
        elif args.command == "search":
            for hit in r.search(args.query, kind="composition"):
                code = r.get(hit.target).data["code"]
                if code:
                    print(f"{code}@{hit.revision}: {title(r, hit.target)}")
                    for fragment in r.read_selection(hit.selection) if hit.selection else ():
                        print(f"  {fragment}")
        elif args.command == "materialize":
            journal.materialize(args.destination)
            print(f"Materialized commit {r.head} at {args.destination}")
        elif args.command == "propose":
            propose(journal, args)


if __name__ == "__main__":
    main()
