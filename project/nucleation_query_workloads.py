"""Independent source-scan workload oracle for #125 (project code, not runtime).

Reads a pinned Nucleation checkout; requires PyYAML only when reading YAML.
No substrate query, index, or legacy evaluator is used to compute matches.
Generated upstream pages are a separate comparison target, not input facts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

SOURCE_REF = "8c02008f6044ffd7e10cb9337726b4428e4ce72a"
SCHEMES = {
    "ARG": "arguments.d", "CLAIM": "claims.d", "LEAD": "leads.d",
    "THEORY": "theory.d", "CASE": "cases.d", "TERM": "terms.d",
    "QUESTION": "questions.d", "SYNTHESIS": "syntheses.d",
    "NOTE": "notes.d", "LIT": "literature.d", "EXEC": "summaries.d",
}
CODE = re.compile(r"\[([A-Z]+-\d+)\]\(")
RETIRED = {"Superseded", "Rejected"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def refs(doc, field):
    value = doc.get(field)
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    require(isinstance(value, list) and all(isinstance(v, str) for v in value),
            f"unsupported reference shape {field}: {value!r}")
    return tuple(value)


def read_source(root):
    import yaml
    head = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"],
                                   text=True).strip()
    require(head == SOURCE_REF, f"wrong source head: {head}")
    docs, hashes = {}, {}
    for scheme, directory in SCHEMES.items():
        for path in sorted((root / "record" / directory).glob(scheme + "-*.md")):
            raw = path.read_bytes()
            lines = raw.decode("utf-8").splitlines()
            require(lines[0] == "---", f"missing frontmatter: {path}")
            end = lines.index("---", 1)
            doc = yaml.safe_load("\n".join(lines[1:end]))
            require(isinstance(doc, dict), f"invalid frontmatter: {path}")
            require(path.stem not in docs, f"duplicate code: {path.stem}")
            docs[path.stem] = doc
            hashes[str(path.relative_to(root))] = hashlib.sha256(raw).hexdigest()
    for relpath in ("luria.yaml", "docs/arguments-by-conclusion.md",
                    "docs/backlog/README.md", "docs/readings-by-line.md",
                    "docs/works/README.md"):
        hashes[relpath] = hashlib.sha256((root / relpath).read_bytes()).hexdigest()
    return docs, hashes


def argument_rows(docs):
    """Exact set rows. A rejected argument remains visible in the outline,
    but contributes no argued_from premise step. Do not filter by the
    standing of the conclusion or by the status of its undercutter.
    """
    conclusions, undercuts, premises = set(), set(), set()
    for arg, data in docs.items():
        if not arg.startswith("ARG-"):
            continue
        cs = {c for c in refs(data, "concludes")
              if c.startswith("CLAIM-") and c in docs}
        conclusions.update((c, arg) for c in cs)
        for c in cs:
            if data.get("status") != "Rejected":
                premises.update((c, arg, p) for p in refs(data, "rests_on")
                                if p.startswith("CLAIM-") and p in docs)
    for u, data in docs.items():
        if u.startswith("CLAIM-"):
            for a in refs(data, "undercuts"):
                undercuts.update((c, arg, u) for c, arg in conclusions if arg == a)
    return {"argued_for": conclusions, "argued_for_undercut": undercuts,
            "argued_from": premises}


def outline_rows(text):
    """Independently recover exact outline tuples from generated Markdown."""
    pairs, triples = set(), set()
    c = a = None
    for line in text.splitlines():
        codes = CODE.findall(line)
        if not codes:
            continue
        if line.startswith("- [CLAIM-"):
            c, a = codes[0], None
        elif line.startswith("  - [ARG-"):
            require(c is not None, "argument outside conclusion")
            a = codes[0]
            pairs.add((c, a))
        elif line.startswith("    - [CLAIM-"):
            require(c is not None and a is not None, "undercut outside argument")
            triples.add((c, a, codes[0]))
    return {"argued_for": pairs, "argued_for_undercut": triples}


def rank_backlog(docs, method=None, delegation=None):
    urgency = {"high": 0, "medium": 1, "low": 2}
    rows = []
    for code, doc in docs.items():
        if not code.startswith("LEAD-") or doc.get("status") != "Open":
            continue
        if method is not None and method not in refs(doc, "method"):
            continue
        if delegation is not None and doc.get("delegation") != delegation:
            continue
        p = doc.get("priority")
        # The pinned template uses Jinja's is number (Python Number,
        # including bool); retain that behavior rather than inventing defaults.
        p = p if isinstance(p, (int, float)) else 50
        rows.append((p, urgency.get(doc.get("urgency"), 3), code))
    return sorted(rows)


def backlog_page(text):
    """The agent-specific section is independent of the method sections."""
    part = text.split("## Delegable to an agent", 1)[1].split("\n## ", 1)[0]
    count = int(re.search(r"(\d+) Open leads", part).group(1))
    return count, [CODE.findall(line)[0] for line in part.splitlines()
                   if line.startswith("|") and CODE.findall(line)]


def reading_users(docs):
    """Map active theories to distinct users and their FIRST lines.
    Match the template's explicit two directions and eligible user schemes.
    """
    result = {}
    inverse = {"CLAIM": ("grounds",), "ARG": ("grounds",),
               "CASE": ("reported_in", "draws_on"), "TERM": ("draws_on",)}
    active = {code for code, d in docs.items()
              if code.startswith("THEORY-") and d.get("status") == "Active"}
    users = {code: set() for code in active}
    for code, doc in docs.items():
        if doc.get("status") in RETIRED:
            continue
        for field in inverse.get(code.split("-")[0], ()):
            for target in refs(doc, field):
                if target in users:
                    users[target].add(code)
    for code in active:
        d = docs[code]
        # supports is not a single primary predicate. The template reads
        # these four fields on the theory side as supplied by Luria.
        for field in ("corroborates", "bounds", "answers", "bears_on"):
            for target in refs(d, field):
                if target in docs and docs[target].get("status") not in RETIRED:
                    users[code].add(target)
        lines = set()
        for user in users[code]:
            value = refs(docs[user], "line")
            if value:
                lines.add(value[0])
        result[code] = (users[code], lines)
    return result


def reading_page(text):
    used = re.search(r"Of (\d+) readings in force,\s*(\d+) serve at least one line and (\d+)\s*serve none", text)
    require(used is not None, "reading summary not found")
    return tuple(map(int, used.groups()))


def compare(actual, expected, name):
    missing, extra = expected - actual, actual - expected
    return {"name": name, "equal": not (missing or extra),
            "actual_count": len(actual), "expected_count": len(expected),
            "missing": sorted(missing), "extra": sorted(extra)}


def run(root):
    docs, hashes = read_source(root)
    arg = argument_rows(docs)
    outline = outline_rows((root / "docs/arguments-by-conclusion.md").read_text())
    comparisons = [compare(arg[key], rows, key) for key, rows in outline.items()]
    ranked = rank_backlog(docs, delegation="agent")
    count, top = backlog_page((root / "docs/backlog/README.md").read_text())
    rank_equal = len(ranked) == count and [r[2] for r in ranked[:15]] == top
    readings = reading_users(docs)
    counts = (len(readings), sum(bool(lines) for _, lines in readings.values()),
              sum(not lines for _, lines in readings.values()))
    expected_counts = reading_page((root / "docs/readings-by-line.md").read_text())
    # Count agreement is deliberately a diagnostic, not complete row parity.
    return {
        "source_ref": SOURCE_REF, "source_sha256": hashes,
        "documents": len(docs), "argument_comparisons": comparisons,
        "argued_from_witness_rows": sorted(arg["argued_from"]),
        "argued_from_pairs": sorted({(c, p) for c, _, p in arg["argued_from"]}),
        "agent_backlog": {"equal": rank_equal, "count": len(ranked),
                          "expected_count": count, "top15": [r[2] for r in ranked[:15]],
                          "expected_top15": top},
        "reading_counts_diagnostic": {"actual": counts, "expected": expected_counts},
        "limitations": ["Source frontmatter scan; not native import or native query parity.",
                        "Only argument outline and agent backlog have complete scoped comparison (outline sets; backlog count and published top15).",
                        "Reading counts are diagnostic only; converse normalization and individual rows require separate validation.",
                        "Raw reference fields used as authored; unresolved targets excluded from argument matches, no remote resolution."],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = run(args.source)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k: v for k, v in report.items()
                      if k not in ("source_sha256", "argued_from_witness_rows", "argued_from_pairs")}, indent=2))
    require(all(c["equal"] for c in report["argument_comparisons"]), "outline differs")
    require(report["agent_backlog"]["equal"], "backlog differs")


if __name__ == "__main__":
    main()
