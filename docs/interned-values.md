# Interned values (opt-in)

This is the second operational physical layout, layered on the compact
integer-handle scheduler. It keeps the exact logical tuples, plan, JSON
commit rows and FTS5. Use:

    from luria_substrate import RealizationRecord
    with RealizationRecord("record.db", storage="interned") as record:
        ...

    python -m luria_substrate.migration compact.db interned.db --storage interned
    python -m luria_substrate.storage_probe interned.db --profile-only

The separate physical marker interned-values-v1 fails closed for older
readers. The JSON and compact formats continue to work, and JSON remains
the default. Copy migration supports all three formats, independently of
plan upgrades.

## Typed values and lexical structure

Tuple BLOBs are sequences of positive varint atom IDs. A unique index
on this short sequence identifies a tuple. Atom kinds distinguish
arbitrary-precision integer decimal bytes, raw UTF-8 strings (including
surrogates via surrogatepass, with explicit surrogate pairs normalized
as in the original JSON tuple codec), and structured strings. The atom digest
index is nonunique: exact kind and bytes determine equality. No hash or
physical ID is a semantic UUID.

Structured strings are deliberately not a semantic JSON type. For a
valid JSON object or array expressed as a logical string, the codec may
replace long, canonically escaped JSON string tokens with references to
raw text atoms. Every other byte (field ordering, whitespace, numeric
spelling, duplicate keys and noncanonical escapes) is retained in a
literal skeleton. A token qualifies only when the raw decoded UTF-8 leaf
is at least 128 bytes and re-escaping with Python's ensure_ascii=True
recovers exactly that token. This allows the same text to occur inside
a revision envelope and independently as a text projection without
storing the whole text twice. Authors, placements and revisions are
still independent logical records. A leaf is not recursively interpreted:
a string containing JSON may have a raw leaf atom and a separate
structured top-level atom. Small metadata is not decomposed recursively.

No allocation on ordinary reads or missing removals; dependencies on
empty keys still allocate handles during maintenance. Atom and tuple
writes join the enclosing transaction. Bounded transaction-local caches
are cleared on rollback and success. Multirow lookups decode bounded
batches of 128 tuples and retrieve their distinct atom handles together. Like compact, pools are append-only,
and a copy rebuild is the current reclamation mechanism. Packed references
inside BLOBs are checked on decode, not SQL foreign keys. No compression,
packed history, external-content FTS or online garbage collection yet.

## Checks and measurements

Exact decoded maintenance tables and commit rows are compared across
formats; tests exercise arbitrary integers, string/integer distinction,
Unicode and unusual JSON spelling, actual shared raw leaves, forced
digest collisions, empty keys, stale writers, rollback, corrupted atom
references, randomized mutation against full evaluation, native captures
and bidirectional copy migrations. The existing runtime benchmark
accepts --storage interned and compares all three operational formats on
the same pinned upstream sample, self-record and synthetic workloads.
Measurements are single-host observations, not Nucleation-scale evidence.
