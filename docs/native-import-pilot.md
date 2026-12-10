# Native Luria import pilot

This is the first source-to-native translation, not the older normalized
fact compatibility database. It produces an independent RealizationRecord
and requires the pinned Luria reader only at import time. Follow the local
record's GL-003 (pilot before sweeping), DP-005 (keep distinctions), DP-007
(evidence versus adoption) and Q-001 (import fidelity). The pilot is intended
for owner review before a corpus sweep; it does not claim native lint parity.

    python -m pip install "luria @ git+https://github.com/dmarx/luria.git@6a9d836918445dae08bdeeaad90b2daa9b8c6bb8"
    python -m luria_substrate.native_import /path/to/luria /tmp/native.db \
      --namespace dmarx/luria --source-ref 6a9d836918445dae08bdeeaad90b2daa9b8c6bb8 \
      --code ADR-007 --code ADR-035 --code ADR-019 --code ADR-009 \
      --code DP-006 --code DP-012 --code DP-017 --code DP-018

Use a stable, isolated checkout of the pinned source. The source ref is a
caller-supplied label, not authenticated or verified by the importer. CI
uses a checkout explicitly pinned to the stated commit. The pilot requires
an explicit sample (no implicit full sweep), reads upstream normalized
document facts across the record to distinguish omitted targets from absent
ones, and creates a new database only. It verifies candidate preservation
in the native commit and publishes the SQLite snapshot without overwriting
an existing destination (same filesystem hard-link support required).

## Mapping

| Source construct | Native representation |
|---|---|
| Scheme | Native type with packed parsed scheme declaration |
| Code | Public code plus deterministic namespace/snapshot-code UUID |
| Source standing | Scheme-scoped term, not a universal Active enum |
| Source document | Immutable full UTF-8 fragment and body composition slicing it |
| Authored frontmatter | Losslessly packed parsed YAML value (date etc. preserved) |
| Interpreted frontmatter | Separate packed upstream metadata, including derivations |
| Source locator and digest | Native properties, original path/ref and SHA-256 |
| Reference declaration | Scheme-scoped predicate with allowed local endpoint types and original declarations |
| Valid selected reference | Native relation assertion, typed reference metadata |
| Unresolved, outside-sample, wrong/unsupported target | Native reference object, not a fabricated document or graph edge |
| Converse | On-demand projection of direct native assertions and declarations |
| Configuration | Full original UTF-8 luria.yaml fragment |

The original Markdown bytes are the immutable source fragment; the body is
a slice with original Unicode code-point coordinates, including CRLF and
non-ASCII content. The native composition is searchable independently.
Original source spelling, ordering, YAML comments, and frontmatter are
preserved through bytes, not inferred from the packed metadata. Source
attribution is deliberately unspecified ("Unattributed upstream source");
the import actor is separate and no authorship is invented. Source version
numbers, history notes and former codes remain metadata. Native revision 1
is a first observation, not a fabricated replay of old Git revisions.
Superseded source standing does not automatically withdraw an object or
create a native supersession event.

Reference rows use the upstream normalized contract reader, including its
alias resolution. They are sets, not occurrence-level raw references.
Outside-sample means the target exists in the source universe and has an
allowed scheme but was not imported. Unresolved means not in the upstream
local document universe, not a determination about external URLs. Wrong
or unsupported target means the exact relation rules do not admit that
target scheme (including the upstream literal '*' behavior).
No missing targets are fabricated as native entities with document standing.

## Inspecting and verification

    from luria_substrate import RealizationRecord
    from luria_substrate.native_import import recover_source, native_references, native_held

    with RealizationRecord("/tmp/native.db") as record:
        raw, authored = recover_source(record, "ADR-007")
        print(record.realize(record.resolve("ADR-007")).text)
        print(native_references(record))
        print(native_held(record))

Candidate verification compares original bytes, body, typed metadata,
scheme/standing, normalized reference rows, and complete direct assertion
tuples. It compares the complete induced held tuple set to the actual
upstream relations.lp Clingo program, including converses. The sample
is not the full source graph. The held helper is on-demand and does not
yet provide native incremental converse semantics. A veto rolls back
the entire import, including text search and native history. Tests include
CRLF/Unicode, nested/date YAML, historical standing, a missing target, a
wrong-kind target, an omitted valid target, a converse, deterministic
repeat imports and an intentionally falsified oracle result.

The CLI emits a reviewable report with sample codes, all nonlocal reference
rows and held rows, source/identity counts, timings, and an explicit
unsupported list. The optional integration workflow runs a real pinned
Luria sample in addition to the synthetic fixture.

## Decisions still open

This version preserves scheme declarations and authored/interpreted values
without compiling every field to independent native field identities or
enforcing legacy vocabulary/cardinality/conditional contracts. Full
configuration includes, derived-field rules, patterns, chains, views, prose
citation/acknowledgement occurrences, journals, fragments and remote
resolution are outside the translation. Renumbering, alias-based identity
reconciliation and subsequent source snapshots are not implemented.
Source code UUIDs are deterministic for a namespace/code pair, not a claim
that a code has the same identity in every source revision. This is a
one-shot bounded import; the report's timings are not Nucleation-scale
performance measurements. The native DB is independent of the project's
own native governance journal.
