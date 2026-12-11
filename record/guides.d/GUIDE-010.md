---
number: 10
title: Native attributed text
status: Current
slug: native-text
section: native
---

# GUIDE-010: Native attributed text

Phase 6 introduces TextRecord, an opt-in native computation plan using the
same identity, revision, event and commit collections as Record. Existing
Phase 5 native databases remain usable with Record; opening them as
TextRecord requires [explicit copy migration](../../docs/plan-migration.md). FTS5 must be available
in the Python SQLite build.

    from luria_substrate import TextRecord, Placement, Selection

    with TextRecord("text.db") as record:
        tx = record.transaction(actor="editor", reason="Compose source material")
        f = tx.fragment("Renewable leases ", authors=["Alice"], source="note:1")
        g = tx.fragment("prevent abandoned jobs.", authors=["Bob"])
        p = Placement.slice(f, 0, 17)
        q = Placement.slice(g, 0, 23)
        work = tx.composition([p, q], code="WORK-001")
        layer = tx.create("term", code="rhetorical-role")
        annotation = tx.annotate(Selection(work, 1, ((0, 17),)), layer, "premise")
        tx.commit()

        hit, = record.search('"leases prevent"', kind="composition")
        print(record.read_selection(hit.selection))
        print(record.realize(work).origins(hit.selection))

        tx = record.transaction(actor="editor", reason="Local wording edit")
        tx.replace_range(work, 0, 9, "Expiring", authors=["Carol"])
        tx.commit()
        print(record.realize(work).text)
        print(record.realize(work, 1).text)

## Text identity and attribution

Fragments, compositions and annotations are native objects. A relation can
refer to any of these objects using its UUID. A fragment is immutable,
including original attribution and source locator, and has revision 1.
Identical bytes from independent authors are not collapsed into one object.
The introducing actor is recorded separately in the native commit.
Attribution is asserted by the caller, not independently authenticated.

A composition's ordered placements refer to slices of immutable fragments.
Placement identity is scoped to the composition and identifies an occurrence,
not the fragment itself. A retained ID must keep the exact source descriptor;
a removed ID may be reintroduced only with that descriptor. A copy into a
different occurrence should use a fresh ID. Placements are not independently
addressable native objects yet. All offsets are zero-based, half-open Unicode
code points (not UTF-8 bytes, graphemes, UTF-16 units or token indices).
NUL and lone surrogates are rejected rather than silently truncating text
in SQLite FTS. Empty fragments and empty compositions are allowed; placements
and selections have nonempty intervals.

Composition revisions are immutable lists of placement descriptors.
Reordering intact placements retains their IDs. replace_range introduces
fresh material, preserves untouched whole placements, and allocates fresh
IDs for partial slices. It never mutates shared material or another
composition. Multiple disjoint edits in one composition can be expressed
as a single revise_composition operation. Nested compositions, dynamic
transclusion, reusable passage entities and a persistent balanced piece
tree are future work; this is an ordered piece-list prototype.

Realization resolves the exact text and its output-to-source map. Historical
realizations use pinned object revisions; source material is always immutable.
Current placement_map and fragment_occurrences provide reverse lookup across
live compositions. Provenance-only changes do not change realized_text or
cause FTS reindexing. They do change the placement map. Historical source
maps are reconstructed on demand.

## Stand-off annotations and reanchoring

An annotation targets a fragment or composition revision, with one or more
ordered, nonoverlapping intervals. Distinct annotations may overlap or nest
without restriction. The layer is a native term ID and value is a JSON value.
An annotation object can carry ordinary native properties, standing and
relations. A creation can target another object's new revision in the same
batch; invalid bounds, missing revisions, and wrong kinds reject the batch.

record.annotations(selection, layer=...) returns currently live annotations
overlapping exactly that target revision. It does not implicitly propagate a
fragment annotation into each occurrence, nor does it reinterpret an old
annotation as current after an edit. Withdrawn annotations retain history.

record.reanchor(selection, revision=...) conservatively maps selected
material through retained placement IDs in the same composition. Insertions
between selected placements can yield discontinuous intervals; removing,
splitting or reordering covered placements raises UnmappedSelection.
This is an explicit review boundary, not proof that meaning is preserved.
Call revise_annotation to accept a new anchor. No fuzzy quote matching,
tokenization, semantic equivalence, or automatic stale-finding generation.
The first implementation checks historical placement descriptors on edits
with new IDs; it is not yet an optimized persistent placement registry.

## Search and transactions

The text plan adds four maintained derived collections: fragment_text,
realized_text, placement_map and text_annotation. Each is partitioned by
native object identity. Current text is indexed in one SQLite FTS5 table
with separate row identity mapping. TextTransaction updates only affected
object IDs and skips rewriting unchanged text. Index updates and the index
head watermark are in the same SQLite transaction as native revisions,
maintained collections and candidate validation. A rejected transaction
rolls everything back. The index can be rebuilt with rebuild_search().

search uses FTS5 query syntax (including phrases crossing piece boundaries),
BM25 ranking and highlight spans decoded into code-point intervals. Results
are exact revision-specific SearchHit objects; score is SQLite's BM25 value
(lower is better). Optional kind filter selects fragments or compositions.
Current index statistics are shared across both kinds. The full body is
returned per hit for this prototype; no historical FTS, origin deduplication,
vector search, trigram index, or streaming result pagination yet.
find_literal is an exact case-sensitive substring scan, including punctuation
and overlapping matches. It is intentionally not an indexed search.

FTS5 is a maintained derivative, not the authority for text or attribution.
The source map and exact selections can be queried without the index.
Read APIs use coherent snapshots; each connection is single-threaded.
The native plan extension API continues to work for text-aware governance
operators; those operators read logical text collections, not the FTS table.

## Scope

This phase deliberately implements one vertical slice before the more
complex ontology transformation and realization planners. No Markdown
migration, NLP token layer, persistent tree, schema contracts, automated
annotation migration or Nucleation-scale native text benchmark is claimed.
The JSON tuple representation duplicates some text in derived indexes.
Profile real workloads before optimizing physical storage.
