"""Publish a disposable, human-readable projection of the native project journal."""
from __future__ import annotations

import argparse
from collections import defaultdict
from html import escape
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlencode, urlsplit

from .journal import Journal, JournalError, entries
from .project_record import ENTRY_TYPES, GOVERNING, check, resolve

REPO = "https://github.com/dmarx/luria-substrate"
LABELS = {"PRINCIPLE": "Principles", "GUIDELINE": "Guidelines", "DECISION": "Decisions",
          "OBSERVATION": "Evidence", "QUESTION": "Questions"}


def e(value):
    return escape(str(value), quote=True)


def safe_url(value):
    if not isinstance(value, str) or any(ord(c) < 32 for c in value):
        return None
    try:
        u = urlsplit(value)
        return value if u.scheme in ("http", "https") and u.hostname and not u.username and not u.password else None
    except ValueError:
        return None


def link(href, label):
    return f'<a href="{e(href)}">{e(label)}</a>'


def inline(text):
    # A deliberately small Markdown subset; never interpret source HTML.
    pattern = r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)|" + chr(96) + r"([^" + chr(96) + r"\n]+)" + chr(96) + r"|\*\*([^*\n]+)\*\*"
    result = []
    pos = 0
    for m in re.finditer(pattern, text):
        result.append(e(text[pos:m.start()]))
        if m[1] is not None and safe_url(m[2]):
            result.append(link(m[2], m[1]))
        elif m[3] is not None:
            result.append("<code>" + e(m[3]) + "</code>")
        elif m[4] is not None:
            result.append("<strong>" + e(m[4]) + "</strong>")
        else:
            result.append(e(m[0]))
        pos = m.end()
    result.append(e(text[pos:]))
    return "".join(result)


def prose(text):
    """Render paragraphs, headings, bullet lists and fenced code safely."""
    out, paragraph, bullets, code = [], [], [], []
    fenced = False
    def flush():
        if paragraph:
            out.append("<p>" + inline(" ".join(paragraph)) + "</p>")
            paragraph.clear()
        if bullets:
            out.append("<ul>" + "".join("<li>" + inline(x) + "</li>" for x in bullets) + "</ul>")
            bullets.clear()
    fence = chr(96) * 3
    for line in text.splitlines():
        if line.startswith(fence):
            if fenced:
                out.append("<pre><code>" + e("\n".join(code)) + "</code></pre>")
                code.clear()
            else:
                flush()
            fenced = not fenced
        elif fenced:
            code.append(line)
        elif not line.strip():
            flush()
        elif re.match(r"^#{1,6} ", line):
            flush()
            hashes, heading = line.split(" ", 1)
            level = min(6, max(2, len(hashes)))
            out.append(f"<h{level}>" + inline(heading) + f"</h{level}>")
        elif line.startswith(("- ", "* ")):
            if paragraph:
                flush()
            bullets.append(line[2:])
        else:
            if bullets:
                flush()
            paragraph.append(line)
    flush()
    if fenced:
        out.append("<pre><code>" + e("\n".join(code)) + "</code></pre>")
    return "".join(out)


def member_ids(record, code):
    view = record.preview(resolve(record, code))
    if view.status != "ok":
        raise JournalError(f"blocked publication view: {code}")
    return {oid for q in view.manifest["queries"].values() for oid in q["members"]}


def status(record, rev):
    data = rev.data
    term = record.at(data["standing"], rev.commit) if data["standing"] else None
    return (term.data["code"] if term else "Unspecified") + (" / withdrawn" if data["withdrawn"] else "")


def page(name, body, journal, source_ref):
    nav = [("index.html", "Overview"), ("review.html", "Review"), ("governing.html", "Governing record"),
           ("browse.html", "All entries"), ("history.html", "Changes")]
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="color-scheme" content="light dark"><title>' + e(name) +
            ' · Luria substrate</title><link rel="stylesheet" href="style.css">'
            '<script src="search.js" defer></script></head><body><a class="skip" href="#main">Skip to content</a>'
            '<header><div class="shell"><a class="brand" href="index.html">Luria / substrate</a>'
            '<nav aria-label="Main navigation">' + " ".join(link(h, l) for h, l in nav) +
            '</nav></div></header><main class="shell" id="main">' + body +
            '</main><footer class="shell"><p>Derived, read-only publication · journal head ' +
            e(journal.record.head) + ' · ' + link(REPO + "/tree/" + source_ref, "Source repository") +
            '</p><p class="digest">Journal SHA-256: ' + e(journal.digest) +
            '</p><p>Standing is record metadata, not an automatic approval. '
            'Feedback belongs in a reviewed semantic transaction.</p></footer></body></html>\n')


def publish(directory, destination, *, source_ref="main"):
    """Build to a fresh directory; never modify the source journal."""
    if source_ref != "main" and not re.fullmatch(r"[0-9a-f]{40}", source_ref):
        raise ValueError("source ref must be a full Git SHA or main")
    dest = Path(destination)
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    directory = Path(directory)
    if dest.resolve().is_relative_to(directory.resolve()):
        raise ValueError("publication must be outside the journal")
    txs = entries(directory)
    with Journal(directory, validate=check) as journal:
        r = journal.record
        if not r.head or r.head != len(txs) or journal.digest != txs[-1].digest:
            raise JournalError("empty or changing journal")
        working = member_ids(r, "WORKING-CONTEXT")
        review = member_ids(r, "OPEN-PROPOSALS")
        types = {resolve(r, name): name for name in ENTRY_TYPES}
        condition = resolve(r, "promotion-condition")
        locator = resolve(r, "source-locator")
        predicates = {resolve(r, name): name for name in ("origin", "evidence", "depends-on")}
        histories = {}
        current = {}
        for oid, kind in sorted(r.facts("identity")):
            if kind != "composition":
                continue
            history = r.history(oid)
            if any(v.data["type_id"] in types for v in history):
                histories[oid] = history
                current[oid] = history[-1]
        if not working | review <= current.keys():
            raise JournalError("publication omitted a view member")
        def filename(oid):
            # Native UUIDs, not mutable codes, are the permalink.
            return "entry-" + oid + ".html"
        def code(oid):
            obj = r.get(oid)
            return (obj.data["code"] or oid) if obj else oid
        def text_of(v):
            return r.realize(v.id, v.number).text
        def title_of(v):
            body = text_of(v).lstrip()
            return body.splitlines()[0].removeprefix("## ") if body else "(empty)"
        def entry_link(oid):
            return link(filename(oid), code(oid) + " · " + title_of(current[oid]))
        def target_link(oid):
            if oid in current:
                return entry_link(oid)
            obj = r.get(oid)
            url = safe_url(obj.data["properties"].get(locator)) if obj else None
            return link(url, code(oid)) if url else e(code(oid))
        def tx_link(n):
            return link(REPO + "/blob/" + source_ref + "/record/transactions/" + f"{n:06}.json",
                        f"Transaction {n}")
        outgoing, incoming = defaultdict(list), defaultdict(list)
        for oid, kind in sorted(r.facts("identity")):
            if kind != "relation":
                continue
            v = r.get(oid)
            if v.data["withdrawn"] or not v.data["relation"]:
                continue
            src, pred, target = v.data["relation"]
            if pred in predicates:
                outgoing[src].append((predicates[pred], target))
                incoming[target].append((predicates[pred], src))
        order = sorted(current, key=lambda oid: (code(oid), oid))
        def cards(ids, *, search=False):
            result = []
            for oid in order:
                if oid not in ids:
                    continue
                v = current[oid]
                s = status(r, v)
                kind = types.get(v.data["type_id"], "Other")
                cond = v.data["properties"].get(condition)
                result.append('<article class="entry"' +
                              (' data-search="' + e(" ".join((code(oid), kind, s, text_of(v), str(cond or "")))) + '"' if search else "") +
                              '><div class="meta">' + e(kind) + ' · ' + e(code(oid)) +
                              ' <span class="standing">' + e(s) + '</span></div><h3>' + entry_link(oid) +
                              '</h3>' + ('<p><strong>Review condition:</strong> ' + e(cond) + '</p>' if cond else '') +
                              '</article>')
            return "".join(result) or "<p>No entries.</p>"
        def changes(items):
            blocks = []
            for n, tx in reversed(items):
                d = tx.data
                changed = sorted({c["id"] for c in d["commands"] if c["id"] in current})
                blocks.append(f'<article class="entry"><div class="meta">{tx_link(n)} · {e(d["actor"])}</div>'
                              f'<h3>{e(d["reason"])}</h3><p>{len(d["commands"])} native commands</p>'
                              + ("<ul>" + "".join("<li>" + entry_link(oid) + "</li>" for oid in changed) + "</ul>" if changed else "") +
                              "</article>")
            return "".join(blocks)
        pages = {}
        def add(name, heading, body):
            pages[name] = page(heading, body, journal, source_ref)
        add("index.html", "Overview",
            '<p class="eyebrow">Human-facing project record</p><h1>What is happening?</h1>'
            '<p class="lede">Inspect the shared knowledge, decisions and evidence steering the project. '
            'This is a projection of the native journal, not another policy store.</p>'
            '<div class="metrics">' + "".join(f'<a href="{href}"><strong>{n}</strong><span>{label}</span></a>'
                for href, n, label in [("review.html", len(review), "Proposed or deferred"),
                    ("governing.html", len(working), "Active governing entries"),
                    ("history.html", r.head, "Journal transactions")]) + '</div>'
            '<h2>Needs review</h2>' + cards(review) + '<h2>Recent developments</h2>' +
            changes(list(enumerate(txs, 1))[-5:]) + '<p>' + link("history.html", "See all changes") + '</p>')
        add("review.html", "Review", '<h1>Review queue</h1><p>Proposed and deferred entries from the native '
            'OPEN-PROPOSALS view. None of these becomes policy merely by appearing here.</p>' + cards(review))
        add("governing.html", "Governing record", '<h1>Active governing record</h1>'
            '<p>Exact membership of WORKING-CONTEXT.</p>' +
            "".join("<h2>" + LABELS[k] + "</h2>" + cards({oid for oid in working if current[oid].data["type_id"] == resolve(r, k)})
                    for k in GOVERNING))
        add("browse.html", "Browse", '<h1>Browse the record</h1><label for="query">Search codes, titles and full text</label>'
            '<input id="query" type="search" placeholder="Search the record…" autocomplete="off">'
            '<p id="search-count" aria-live="polite"></p>' +
            "".join("<section><h2>" + LABELS[k] + "</h2>" + cards({oid for oid in current if current[oid].data["type_id"] == resolve(r, k)}, search=True) + "</section>" for k in ENTRY_TYPES) +
            ("<section><h2>Former entries</h2>" + cards({oid for oid in current if current[oid].data["type_id"] not in types}, search=True) + "</section>"
             if any(v.data["type_id"] not in types for v in current.values()) else ""))
        add("history.html", "Changes", '<h1>Journal history</h1><label for="since">Show transactions after head</label>'
            '<input id="since" type="number" min="0" max="' + str(r.head) + '" value="0">'
            + '<div id="changes">' + changes(list(enumerate(txs, 1))) + '</div>')
        for oid in order:
            v = current[oid]
            d = v.data
            s = status(r, v)
            body = '<p class="eyebrow">' + e(types.get(d["type_id"], "Former entry")) + ' / ' + e(code(oid)) + '</p>'
            body += '<h1>' + e(title_of(v)) + '</h1><p class="standing">' + e(s) + ' · Revision ' + str(v.number) + '</p>'
            if d["properties"].get(condition):
                body += '<aside><strong>Review condition</strong><p>' + e(d["properties"][condition]) + '</p></aside>'
            body += '<article class="prose">' + prose(text_of(v).lstrip().partition("\n")[2]) + '</article>'
            for heading, relations in [("Evidence, origins and dependencies", outgoing[oid]), ("Backlinks", incoming[oid])]:
                body += '<h2>' + heading + '</h2>' + ("<ul>" + "".join("<li>" + e(pred) + ": " + target_link(target) + "</li>" for pred, target in sorted(set(relations))) + "</ul>" if relations else "<p>None recorded.</p>")
            if d["successors"]:
                body += '<h2>Successors</h2><ul>' + "".join("<li>" + target_link(x) + "</li>" for x in d["successors"]) + '</ul>'
            body += '<h2>Revision history and attribution</h2>'
            for old in reversed(histories[oid]):
                material = r.realize(oid, old.number)
                authors = sorted({a for src in material.sources for a in r.revision(src.fragment, 1).data["text"].get("authors", [])})
                body += f'<details id="revision-{old.number}"><summary>Revision {old.number} · {e(status(r, old))} · transaction {old.commit}</summary>'
                body += '<p>' + tx_link(old.commit) + ' · ' + e(txs[old.commit-1].data["actor"]) + '</p>'
                body += '<p>Material attribution: ' + e(", ".join(authors) or "Not specified") + '</p>'
                body += '<p>Code: ' + e(old.data["code"] or "None") + '</p><pre class="source">' + e(material.text) + '</pre></details>'
            feedback = REPO + "/issues/new?" + urlencode({"title": f"Record feedback: {code(oid)}", "body": f"Record identity: {oid}\nRevision: {v.number}\nJournal head: {r.head}\nJournal digest: {journal.digest}\n\nFeedback:\n"})
            body += '<p class="feedback">' + link(feedback, "Discuss or request a change on GitHub") + '</p><p class="digest">Identity: ' + e(oid) + '</p>'
            add(filename(oid), title_of(v), body)
        pages["style.css"] = CSS
        pages["search.js"] = JS
        pages["manifest.json"] = json.dumps({"head": r.head, "journal_digest": journal.digest, "source_ref": source_ref,
            "working": sorted(working), "review": sorted(review), "entries": {oid: filename(oid) for oid in order}}, sort_keys=True, indent=2) + "\n"
        if [x.digest for x in entries(directory)] != [x.digest for x in txs]:
            raise JournalError("journal changed during publication")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".publication-", dir=dest.parent) as tmp:
            candidate = Path(tmp) / "site"
            candidate.mkdir()
            for name, content in sorted(pages.items()):
                (candidate / name).write_text(content, encoding="utf-8", newline="\n")
            if dest.exists() or dest.is_symlink():
                raise FileExistsError(dest)
            os.rename(candidate, dest)
        return len(current)


CSS = """
:root{color-scheme:light dark;--bg:#faf9f6;--ink:#242824;--muted:#5e665f;--line:#d8ded5;--card:#fff;--accent:#205d46}
@media(prefers-color-scheme:dark){:root{--bg:#18201d;--ink:#eef2ec;--muted:#b6c2ba;--line:#43544b;--card:#222d27;--accent:#a3e3bf}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.65 system-ui,sans-serif}
.shell{max-width:860px;margin:auto;padding:1.2rem clamp(1rem,4vw,2rem)}header{border-bottom:1px solid var(--line);background:var(--card)}
.brand{font-size:1.2rem;font-weight:750;text-decoration:none}nav{display:flex;gap:.6rem 1.2rem;flex-wrap:wrap;margin-top:.7rem}
a{color:var(--accent);text-underline-offset:3px;overflow-wrap:anywhere}a:focus-visible,input:focus-visible,summary:focus-visible{outline:3px solid var(--accent);outline-offset:3px}
h1,h2,h3{line-height:1.22;overflow-wrap:anywhere}h1{font-size:clamp(2rem,5vw,3rem);letter-spacing:-.04em;margin:.3em 0 .5em}
h2{margin-top:2em;font-size:1.45rem}h3{font-size:1.07rem;margin:.35em 0}.eyebrow,.meta,.digest{font-size:.83rem;color:var(--muted);overflow-wrap:anywhere}
.lede{font-size:1.12rem;color:var(--muted)}.entry,aside,details{border:1px solid var(--line);border-radius:10px;padding:1rem;background:var(--card);margin:.65rem 0}
.entry p{margin:.4em 0}.standing{font-weight:650;color:var(--accent)}.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:.65rem}
.metrics a{display:flex;flex-direction:column;padding:1rem;border:1px solid var(--line);border-radius:10px;background:var(--card);text-decoration:none}
.metrics strong{font-size:2rem;line-height:1.2}.metrics span{font-size:.85rem}input{display:block;font:inherit;color:var(--ink);background:var(--card);border:1px solid var(--line);border-radius:6px;padding:.6rem;width:100%;margin:.4rem 0}
input[type=number]{max-width:12rem}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--bg);padding:.8rem;border-radius:6px;font-size:.85rem}
code{overflow-wrap:anywhere}summary{cursor:pointer;font-weight:600}footer{border-top:1px solid var(--line);color:var(--muted);font-size:.85rem}.skip{position:absolute;left:-999px}.skip:focus{position:static}.feedback{margin-top:2rem}[hidden]{display:none!important}
"""
JS = """
"use strict";
const q = document.querySelector("#query");
if (q) {
  const cards = [...document.querySelectorAll("[data-search]")];
  const filter = () => {
    const terms = q.value.toLowerCase().trim().split(/\\s+/).filter(Boolean);
    let count = 0;
    for (const card of cards) {
      card.hidden = !terms.every(term => card.dataset.search.toLowerCase().includes(term));
      if (!card.hidden) count++;
    }
    for (const section of document.querySelectorAll("main section")) {
      section.hidden = !section.querySelector("[data-search]:not([hidden])");
    }
    document.querySelector("#search-count").textContent = count + " matching entries";
  };
  q.addEventListener("input", filter);
  filter();
}
const since = document.querySelector("#since");
if (since) {
  const cards = [...document.querySelectorAll("#changes article")];
  const filter = () => cards.forEach((card, i) => {card.hidden = cards.length - i <= Number(since.value);});
  since.addEventListener("input", filter);
  filter();
}
if (location.hash.startsWith("#revision-")) {
  const target = document.getElementById(location.hash.slice(1));
  if (target && target.tagName === "DETAILS") target.open = true;
}
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--journal", type=Path, default=Path("record/transactions"))
    parser.add_argument("--source-ref", default="main")
    args = parser.parse_args(argv)
    count = publish(args.journal, args.destination, source_ref=args.source_ref)
    print(f"Published {count} record entries to {args.destination}")


if __name__ == "__main__":
    main()
