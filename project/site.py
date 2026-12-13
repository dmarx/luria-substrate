"""Publish a disposable, human-readable projection of the native project journal."""
from __future__ import annotations

from collections import defaultdict
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import urlencode, urlsplit

from luria_substrate.journal import JournalError
from luria_substrate.publication_templates import EMPTY, HTML, join_html
from luria_substrate.project_record import ENTRY_TYPES, GOVERNING, resolve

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


def inline(text):
    # A deliberately small Markdown subset; never interpret source HTML.
    pattern = r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)|" + chr(96) + r"([^" + chr(96) + r"\n]+)" + chr(96) + r"|\*\*([^*\n]+)\*\*"
    result = []
    pos = 0
    for m in re.finditer(pattern, text):
        result.append(e(text[pos:m.start()]))
        if m[1] is not None and safe_url(m[2]):
            result.append(f'<a href="{e(m[2])}">{e(m[1])}</a>')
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
    return HTML("".join(out))


def member_ids(record, code):
    view = record.preview(resolve(record, code))
    if view.status != "ok":
        raise JournalError(f"blocked publication view: {code}")
    return {oid for q in view.manifest["queries"].values() for oid in q["members"]}


def status(record, rev):
    data = rev.data
    term = record.at(data["standing"], rev.commit) if data["standing"] else None
    return (term.data["code"] if term else "Unspecified") + (" / withdrawn" if data["withdrawn"] else "")


def render_site(journal, txs, documents, text_files, configured_views, *, source_ref, presentation):
    """This project's site adapter; generic delivery does not import it."""
    settings = presentation.config["site"]
    from luria_substrate.publication_templates import output_name
    repository = settings["repository"]
    if not safe_url(repository):
        raise ValueError("invalid repository URL")
    for row in settings["navigation"]:
        if type(row) is not dict or set(row) != {"output", "label"} or type(row["label"]) is not str:
            raise ValueError("invalid navigation binding")
        output_name(row["output"])
    render = presentation.render
    def link(href, label):
        return render("link", href=href, label=label)
    navigation = join_html(link(row["output"], row["label"]) for row in
        [*settings["navigation"], *({"output": p["output"], "label": p["navigation"]}
                                    for p, _ in configured_views if p.get("navigation"))])
    def page(name, body):
        return render("layout", name=name, body=body, head=journal.record.head,
                      source_url=repository + "/tree/" + source_ref, digest=journal.digest,
                      site_title=settings["title"], brand=settings["brand"], navigation=navigation)

    r = journal.record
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
        return link(url, code(oid)) if url else code(oid)
    def tx_link(n):
        return link(repository + "/blob/" + source_ref + "/" + settings["transaction_path"] + "/" + f"{n:06}.json",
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
            result.append(render("card", kind=kind, code=code(oid), standing=s,
                entry_link=entry_link(oid),
                search_attr=render("search-attribute", search=" ".join(
                    (code(oid), kind, s, text_of(v), str(cond or "")))) if search else EMPTY,
                condition=render("card-condition", condition=cond) if cond else EMPTY))
        return join_html(result) if result else render("empty", message="No entries.")

    def items_list(items, *, empty=EMPTY):
        items = list(items)
        return render("list", items=join_html(items)) if items else empty

    def changes(items):
        blocks = []
        for n, tx in reversed(items):
            d = tx.data
            changed = sorted({c["id"] for c in d["commands"] if c["id"] in current})
            blocks.append(render("change", transaction=tx_link(n), actor=d["actor"],
                reason=d["reason"], command_count=len(d["commands"]),
                entries=items_list(render("list-item", item=entry_link(oid)) for oid in changed)))
        return join_html(blocks)

    def section(heading, ids, *, search=False):
        return render("section", heading=heading, entries=cards(ids, search=search))

    pages = {}
    def add(name, heading, template_name, **data):
        if name in pages or name in text_files:
            raise ValueError(f"conflicting publication output: {name}")
        pages[name] = page(heading, render(template_name, **data))

    add("index.html", "Overview", "overview", review_count=len(review),
        working_count=len(working), head=r.head, review=cards(review),
        changes=changes(list(enumerate(txs, 1))[-5:]),
        documentation=render("documentation-summary", count=sum(d.status != "fresh" for d in documents)))
    doc_review = [render("documentation-card", code=d.code, status=d.status,
                          href=f"document-{d.id}.html", markdown_href=f"document-{d.id}.md")
                  for d in documents if d.status != "fresh"]
    add("review.html", "Review", "review", entries=cards(review),
        document_review=join_html(doc_review) if doc_review else render("empty", message="No documentation requires review."))
    add("governing.html", "Governing record", "governing", sections=join_html(
        section(LABELS[k], {oid for oid in working if current[oid].data["type_id"] == resolve(r, k)})
        for k in GOVERNING))
    sections = [section(LABELS[k], {oid for oid in current if current[oid].data["type_id"] == resolve(r, k)}, search=True)
                for k in ENTRY_TYPES]
    former = {oid for oid in current if current[oid].data["type_id"] not in types}
    if former:
        sections.append(section("Former entries", former, search=True))
    add("browse.html", "Browse", "browse", sections=join_html(sections))
    add("history.html", "Changes", "history", head=r.head, changes=changes(list(enumerate(txs, 1))))
    for oid in order:
        v = current[oid]
        d = v.data
        cond = d["properties"].get(condition)
        relation_sections = []
        for heading, relations in [("Evidence, origins and dependencies", outgoing[oid]), ("Backlinks", incoming[oid])]:
            relation_sections.append(render("relation-section", heading=heading,
                items=items_list((render("relation-item", predicate=pred, target=target_link(target))
                    for pred, target in sorted(set(relations))),
                    empty=render("empty", message="None recorded."))))
        successors = (render("successors", items=items_list(
            render("list-item", item=target_link(x)) for x in d["successors"]))
            if d["successors"] else EMPTY)
        revisions = []
        for old in reversed(histories[oid]):
            material = r.realize(oid, old.number)
            authors = sorted({a for src in material.sources for a in r.revision(src.fragment, 1).data["text"].get("authors", [])})
            revisions.append(render("revision", number=old.number, standing=status(r, old),
                commit=old.commit, transaction=tx_link(old.commit), actor=txs[old.commit-1].data["actor"],
                authors=", ".join(authors) or "Not specified", code=old.data["code"] or "None", text=material.text))
        feedback = repository + "/issues/new?" + urlencode({"title": f"Record feedback: {code(oid)}", "body": f"Record identity: {oid}\nRevision: {v.number}\nJournal head: {r.head}\nJournal digest: {journal.digest}\n\nFeedback:\n"})
        add(filename(oid), title_of(v), "detail", kind=types.get(d["type_id"], "Former entry"),
            code=code(oid), title=title_of(v), standing=status(r, v), number=v.number,
            condition=render("detail-condition", condition=cond) if cond else EMPTY,
            prose=prose(text_of(v).lstrip().partition("\n")[2]), relations=join_html(relation_sections),
            successors=successors, history=join_html(revisions),
            documentation=items_list(render("list-item", item=link(f"document-{doc.id}.html", f"{doc.code} · {doc.status}"))
                for doc in documents if oid in {p["id"] for p in doc.dependencies[1:]}),
            included=items_list(render("list-item", item=link(f"document-{doc.id}.html", f"{doc.code} · {doc.status}"))
                for doc in documents if oid in {s["material"] for s in doc.publication_manifest["manifest"].get("sources", [])}),
            feedback=link(feedback, "Discuss or request a change on GitHub"), identity=oid)
    doc_cards = []
    passage_cards = []
    artifacts = {d.id: d for d in documents}
    def justification_cards(d):
        return join_html(render("span-justification", id=a["id"], code=a["code"],
                                status=a["status"], anchor_status=a["anchor_status"],
                                revision=a["anchor"][1], quote=" … ".join(a["quote"]),
                                rationale=a["rationale"], premises=items_list(
                                    render("list-item", item=join_html((
                                        link(f"{filename(p['id'])}#revision-{p['revision']}", f"{p['code']}@{p['revision']}"),
                                        render("plain", value=f" [{p['status']}; current {p['current_revision']}]"))))
                                    for p in a["premises"]))
                         for a in d.justifications)

    for d in documents:
        filename_doc = f"document-{d.id}.html"
        (passage_cards if d.kind == "passage" else doc_cards).append(render("documentation-card", code=d.code, status=d.status,
                                href=filename_doc, markdown_href=f"document-{d.id}.md"))
        def revision_link(ident, number):
            if number is None:
                return "absent"
            if isinstance(number, list):
                return join_html(revision_link(ident, n) if ident in current or ident in artifacts
                                 else render("plain", value=f"{code(ident)}@{n} ")
                                 for n in number)
            if ident in current:
                return link(f"{filename(ident)}#revision-{number}", f"{code(ident)}@{number}")
            if ident in artifacts:
                return link(f"document-{ident}.html#revision-{number}", f"{code(ident)}@{number}")
            return f"{code(ident)}@{number}"
        premises = items_list(render("list-item", item=revision_link(p["id"], p["revision"]))
                              for p in d.dependencies[1:] if p["role"] == "premise")
        changed = items_list(render("documentation-change",
                             before=revision_link(c["id"], c["before"]),
                             after=revision_link(c["id"], c["after"])) for c in d.changes)
        add(filename_doc, d.code, "documentation-detail", code=d.code, status=d.status,
            justifications=justification_cards(d) or render("empty", message="No span justifications."),
            text=prose(text_files[f"document-{d.id}.md"]), markdown_href=f"document-{d.id}.md",
            premises=premises or render("empty", message="No direct premises."),
            changed=changed or render("empty", message="No changed inputs recorded."),
            baseline=tx_link(d.baseline_commit) if d.baseline_commit else "Not reviewed",
            children=items_list(render("list-item", item=link(f"document-{c['id']}.html", f"{c['code']} · {c['status']}")) for c in d.children),
            consumers=items_list(render("list-item", item=link(f"document-{parent.id}.html", f"{parent.code} · {parent.status}"))
                                 for parent in documents if d.id != parent.id and d.id in {p["id"] for p in parent.dependencies[1:]}),
            sources=items_list(render("list-item", item=link(f"document-{x['id']}.html", f"{x['code']}@{x['revision']}"))
                               for x in d.dependencies[1:] if x["role"] == "transitive" and x["id"] in artifacts),
            history=join_html(render("documentation-revision", number=v.number, transaction=tx_link(v.commit),
                text=r.realize(d.id, v.number).text) for v in reversed(r.history(d.id))))
    add("documentation.html", "Documentation", "documentation",
        entries=join_html(doc_cards) if doc_cards else render("empty", message="No documents."),
        passages=join_html(passage_cards) if passage_cards else render("empty", message="No reusable passages."))
    # Type counts and member pages are project-site projections, not new
    # native publication semantics. Use the same selected record snapshot
    # and exact type identity (never a mutable code or a kernel kind).
    type_membership = {}
    def type_directory(binding, selection):
        rows = []
        for section in selection.metadata["sections"]:
            if section.get("kind") != "type":
                continue
            for definition in section["members"]:
                tid = definition["id"]
                label = definition["code"] or tid
                href = "type-members-" + tid + ".html"
                members = sorted((r.revision(oid) for _, oid in r.lookup("type_members", (tid,))),
                                 key=lambda v: (v.data["code"] or "", v.id))
                if tid not in type_membership:
                    cards = []
                    for v in members:
                        d = v.data
                        member_label = d["code"] or v.id
                        detail = (entry_link(v.id) if v.id in current else
                                  link(f"document-{v.id}.html", member_label) if v.id in artifacts else
                                  render("plain", value=member_label))
                        lifecycle = "Superseded" if d["successors"] else "Live"
                        fields = {code(f): value for f, value in d["properties"].items()}
                        # Composition bodies are authored material; annotation
                        # values and other kinds are readable as exact data.
                        material = prose(text_of(v)) if v.kind == "composition" else EMPTY
                        cards.append(render("type-member", id=v.id, detail=detail,
                            kind=v.kind, standing=status(r, v), lifecycle=lifecycle,
                            revision=v.number, transaction=tx_link(v.commit),
                            material=material, properties=json.dumps(fields, ensure_ascii=False, indent=2, sort_keys=True),
                            payload=json.dumps(d, ensure_ascii=False, indent=2, sort_keys=True)))
                    add(href, label + " members", "type-members", title=label,
                        count=len(members), type_revision=definition["revision"], identity=tid,
                        dictionary=link(binding["output"], "Back to data dictionary"),
                        entries=join_html(cards) if cards else render("empty", message="No current members."))
                    type_membership[tid] = {
                        "page":href, "type_revision":definition["revision"],
                        "count":len(members),
                        "members":[{"id":v.id,"revision":v.number,"kind":v.kind} for v in members]}
                rows.append(render("type-count", id=tid, name=label,
                                   href=href, count=len(members), lifecycle=definition["standing"]))
        return render("type-counts", rows=join_html(rows)) if rows else EMPTY

    for binding, selection in configured_views:
        references = items_list(render("list-item", item=entry_link(m["id"]) if m["id"] in current else target_link(m["id"]))
                                for section in selection.metadata["sections"] for m in section["members"])
        explanation = EMPTY
        if binding.get("explanation"):
            intro = next((d for d in documents if d.code == binding["explanation"]), None)
            if intro is None:
                raise ValueError("configured explanation document unavailable")
            explanation = link(f"document-{intro.id}.html", binding.get("explanation_label", "About this publication"))
        add(binding["output"], binding["title"], binding["role"],
            text=join_html((type_directory(binding, selection), prose(selection.text))),
            references=references, explanation=explanation, markdown_href=binding["markdown"],
            title=binding["title"], code=selection.code)
    from .topology_page import render_topology
    topology_html, topology_data = render_topology(r)
    pages["data-model.html"] = page("Data model", topology_html)
    pages["data-model.json"] = json.dumps(topology_data, sort_keys=True, ensure_ascii=True, indent=2) + "\n"
    from .ontology_lineage import render_lineage
    pages["ontology-evolution.html"] = page("Ontology evolution", render_lineage(r, tx_link))
    from .ci_latency import render_ci_latency
    ci_data = json.loads(presentation.assets["ci-latency.json"])
    pages["ci-latency.html"] = page("CI latency", render_ci_latency(ci_data))
    pages.update(text_files)
    for name, data in presentation.assets.items():
        if name in pages:
            raise ValueError(f"conflicting asset output: {name}")
        pages[name] = data
    for row in settings["navigation"]:
        if row["output"] not in pages:
            raise ValueError("navigation target not published")
    return pages, {"working": sorted(working), "review": sorted(review),
                   "entries": {oid: filename(oid) for oid in order},
                   "type_membership": type_membership}
