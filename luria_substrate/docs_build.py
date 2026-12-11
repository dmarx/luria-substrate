"""Build the Luria documentation views from guides and native governance."""
from __future__ import annotations

import argparse
import re
from pathlib import Path
import tempfile

from .journal import Journal
from .project_record import ENTRY_TYPES, _members, check, resolve, title


def native_context(directory):
    with Journal(directory, validate=check) as journal:
        record = journal.record
        lines = [
            f"Journal head {record.head}.",
            "",
            "## Standing",
            "",
            "| Code | Standing | Entry |",
            "|---|---|---|",
        ]
        for kind in ENTRY_TYPES:
            for oid in sorted(_members(record, kind), key=lambda oid: record.get(oid).data["code"]):
                data = record.get(oid).data
                standing = record.get(data["standing"]).data["code"]
                name = title(record, oid).replace("|", r"\|")
                lines.append(f"| `{data['code']}` | {standing} | {name} |")
        for code, heading in (
            ("WORKING-CONTEXT", "Governing context"),
            ("OPEN-PROPOSALS", "Open proposals"),
        ):
            text = record.preview(resolve(record, code)).text.strip()
            # The native views have their own H1. Place their sections
            # under the documentation page's corresponding heading.
            if text.startswith("# "):
                text = text.partition("\n")[2].lstrip("\n")
            text = re.sub(r"^(#{1,5} )", r"#\1", text, flags=re.MULTILINE)
            lines += ["", f"## {heading}", "", text]
        return "\n".join(lines) + "\n"


def build(root, *, check_only=False, lint=False):
    from luria import adr_index
    from luria.config import rooted

    scratch = root / ".luria-docs"
    scratch.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="context-", dir=scratch) as temp:
        source = Path(temp) / "native-context.md"
        source.write_text(native_context(root / "record/transactions"), encoding="utf-8")
        source.replace(scratch / source.name)
    with rooted(root):
        adr_index.run(check=check_only)
        if lint:
            from luria.lint import run
            run()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if a generated file is stale")
    parser.add_argument("--lint", action="store_true", help="also run Luria documentation lint")
    args = parser.parse_args(argv)
    build(Path.cwd(), check_only=args.check, lint=args.lint)


if __name__ == "__main__":
    main()
