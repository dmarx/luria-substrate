# Native Luria import pilot

This is the first source-to-native translation, not the older normalized
fact compatibility database. It produces an independent ImportRecord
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
ones, and creates a new database unless an explicit reconciliation mapping is supplied.
The initial import verifies candidate preservation and publishes without
overwriting an existing destination (same filesystem hard-link support required).

## Mapping

| Source construct | Native representation |
|---|---|
| Scheme | Native type with packed parsed scheme declaration |
| Code | Public code plus deterministic namespace/snapshot-code UUID |
| Source standing | Scheme-scoped term and declared standing vocabulary |
| Field contract | Scheme-scoped native field with effective declaration, cardinality and required presence |
| Declared vocabulary | Native vocabulary and term identities, including unobserved members |
| Source document | Immutable full UTF-8 fragment and body composition slicing it |
| Authored frontmatter | Losslessly packed parsed YAML value (date etc. preserved) |
| Interpreted frontmatter | Separate packed upstream metadata, including derivations |
| Source locator and digest | Native properties, original path/ref and SHA-256 |
| Reference declaration | Scheme-scoped predicate with allowed local endpoint types and original declarations |
| Valid selected reference | Native relation assertion, typed reference metadata |
| Unresolved, outside-sample, wrong/unsupported target | Native reference object, not a fabricated document or graph edge |
| Converse | Incrementally maintained held rows keyed by independent assertion support |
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

    from luria_substrate.import_projection import ImportRecord
    from luria_substrate.native_import import recover_source, native_references, native_held

    with ImportRecord("/tmp/native.db") as record:
        raw, authored = recover_source(record, "ADR-007")
        print(record.realize(record.resolve("ADR-007")).text)
        print(native_references(record))
        print(native_held(record))

Candidate verification compares original bytes, body, typed metadata,
scheme/standing, normalized reference rows, and complete direct assertion
tuples. It compares the complete induced held tuple set to the actual
upstream relations.lp Clingo program, including converses. The sample is an
induced source graph. A veto rolls back the entire import, including text search and native history. Tests include
CRLF/Unicode, nested/date YAML, historical standing, a missing target, a
wrong-kind target, an omitted valid target, a converse, deterministic
repeat imports and an intentionally falsified oracle result.

The CLI emits a reviewable report with sample codes, all nonlocal reference
rows and held rows, source/identity counts, timings, and an explicit
unsupported list. The optional integration workflow runs a real pinned
Luria sample in addition to the synthetic fixture.

## Maintained converse projection

New CLI imports use the `ImportRecord` plan. Each live assertion contributes
its direct row and rows licensed by receiver-side converse declarations.
The store takes the distinct union of contributions. Withdrawing one
assertion removes only its support. Assertions retain their native
identities and original reference metadata. This projection excludes
withdrawn endpoints and predicates, and respects revised endpoint
contracts. Missing, omitted and invalid references remain recoverable
reference objects. An empty converse lookup is tracked so a later
declaration can invalidate the affected assertion.

Held tuples use the current public document codes. A native code change
updates the projection while preserving assertions attached to the object
identity. Each source observation resolves its references through the pinned
reader. Alias spellings and historical source material remain recoverable.

Open older pilot databases with `RealizationRecord` for the on-demand
`native_held` helper, or copy one to the maintained plan:

```sh
python -m luria_substrate.migration old.db maintained.db --target import
```

The copy preserves native history and reconstructs held rows from
authoritative facts. Synthetic tests compare complete held sets against
Clingo and fresh rebuilds through converse additions and removals, redundant
support, retraction, public-code changes and endpoint-contract edits. The
pinned Luria and Nucleation samples exercise the same plan at import.

## Field and standing pilot for issue 16

The importer creates native field identities from the upstream compiled
scheme contract, including shared field uses. It represents closed
vocabulary values as native term references, open vocabulary values as
strings, and declared integers as integers. Other values use typed YAML
packing on each field. Authored values stay in the original bytes and the
separate authored metadata. The field properties represent the interpreted
snapshot, and the relation objects hold resolved reference assertions.
Missing fields stay absent. Incompatible interpreted values remain
recoverable and appear as projection gaps. Native requiredness checks
presence; upstream nonblank checks have a broader scope.

The report includes all translated definitions, the declared vocabulary
words, source standing roles, projection gaps, native findings and
conditional readings. The importer compares complete normalized field
rows to the upstream export, compares conditional readings reconstructed
from the saved definitions and interpreted values to upstream contract
evaluation, and compares held tuples to Clingo. Conditional rules are
evaluated at import time. Standing roles and unsupported transition
declarations remain reviewable source evidence. The pinned upstream
compiler exposes no explicit allowed-transition contract, so this pilot
leaves native transition policy unset.

Run the heterogeneous sample from Nucleation commit
`44ca87077b4f7766f425fb6334bf59cd4f77aa4b` using the same pinned reader as
above:

```sh
python -m luria_substrate.native_import /path/to/Nucleation /tmp/nucleation-native.db \
  --namespace dmarx/Nucleation --source-ref 44ca87077b4f7766f425fb6334bf59cd4f77aa4b \
  --code ADR-048 --code LEAD-001 --code LIT-001 --code LIT-022 \
  --code NOTE-001 --code QUESTION-493 > /tmp/nucleation-mapping.json
```

The six documents spanned five schemes and recovered 39,139 source bytes.
The run compared 81 normalized field rows, six conditional readings and
two direct assertions. The complete held result was:

| Scheme | Field | Source | Target |
|---|---|---|---|
| LEAD | advances | LEAD-001 | QUESTION-493 |
| NOTE | paper | NOTE-001 | LIT-022 |
| QUESTION | advanced_by | QUESTION-493 | LEAD-001 |

The sample produced zero projection gaps and zero native findings. The
report identifies LEAD priority bounds and defaults and LIT field groups
as unsupported native enforcement. The existing eight-document Luria
sample also passed with 83 normalized rows, eight conditional readings
and three held rows. Review these cases and the full mapping before any
corpus sweep.

### Defaults and keys outside the scheme contract

The owner reviewed the issue 16 mapping (ADR-014). Two gaps were closed.
Three choices were confirmed.

Every scheme field definition carries `@legacy/field/contract-coverage`.
The value is `declared` for a field the compiled scheme contract names.
It is `undeclared` for a frontmatter key that occurs in the sample but
not in that contract. Undeclared keys get ordinary per-scheme native
fields holding their interpreted values. Examples are LIT's `arxiv`,
`doi` and `url`, and Luria conventions such as `title`, `number` and
`history`. A key that a later snapshot declares keeps its field identity.

A representable declared default is stored on the field definition as
`@legacy/field/declared-default`, never on documents. Use
`effective_value(record, code, field)` from `luria_substrate.import_contracts`
to read a field. It returns one of four states:

- `interpreted`: the native value.
- `projection-gap`: a nonblank interpreted value the native field cannot hold.
- `declared-default`: unset, meaning absent, null or blank, with a declared default.
- `absent`: unset and no default.

At the pinned Nucleation commit, LEAD-001 omits `priority` and reads as
`declared-default 50`. LEAD-077 reads as `interpreted 30`.

Confirmed choices:

- Native fields hold interpreted values. Authored bytes and both metadata
  copies remain recoverable.
- Multivalued fields keep order and duplicates.
- A null on a typed field is unset, not a finding.

Standing roles (active, retires-on, successor) remain evidence only;
their enforcement belongs to the governance work in issue 20. Integer
bounds are enforced by the opt-in governed plan. Field groups and
uniqueness are still unsupported. Their member keys now have native
fields to state rules over.

The extended sample adds LEAD-077 (explicit priority) and LIT-002 (both
`arxiv` and `doi`):

```sh
python -m luria_substrate.native_import /path/to/Nucleation /tmp/nucleation-native.db \
  --namespace dmarx/Nucleation --source-ref 44ca87077b4f7766f425fb6334bf59cd4f77aa4b \
  --code ADR-048 --code LEAD-001 --code LEAD-077 --code LIT-001 --code LIT-002 \
  --code LIT-022 --code NOTE-001 --code QUESTION-493 > /tmp/nucleation-mapping.json
```

It recovered 50,803 bytes. All 129 normalized field rows matched, the 3
held rows matched Clingo, and there were no native findings. Every one of
the 4,172 LIT documents at this commit sets at least one of `arxiv`, `doi`
or `url`. No frontmatter in the corpus uses an explicit `null` or `~`, so
the null and group-violation cases are exercised only by fixtures.

## Reconcile a second source snapshot

The initial import stores a manifest with the source ref, a digest of the
selected input, document revisions and the configuration fragment. Reconciliation uses an
explicit JSON mapping. Every old and selected new code must appear exactly
once on its respective side. The supported groups are:

| Kind | Old → new | Effect |
|---|---|---|
| `continue` | One → one with the same code | Preserve document identity |
| `rename` | One → one with a different code | Preserve document identity |
| `reuse` | One → one with the same code | Release the code and allocate a new identity |
| `remove`, `add` | One → zero, zero → one | Withdraw or introduce the selected document |
| `supersession` | One → one | Record source lineage with distinct identities |
| `split`, `merge` | One → multiple, multiple → one | Record source lineage with distinct identities |
| `ambiguous` | Unresolved candidates | Refuse the transaction until reviewed |

Supersession, split and merge describe source lineage in the manifest.
They do not create native supersession events or assign a standing. A
withdrawal reflects removal from the imported sample. Continuing an
identity across schemes is refused. Review all map entries, even when the
source code stays the same. The importer does not derive a mapping from
shared text, aliases, `formerly` or Git rename detection.

The bounded issue #18 pilot used these three GitHub-reported renames,
cross-checked with each numbered file's `formerly` field:

```json
[
  {"kind":"rename","before":["ARG-tmpiypc1"],"after":["ARG-319"]},
  {"kind":"rename","before":["CLAIM-tmpu0paj"],"after":["CLAIM-1993"]},
  {"kind":"rename","before":["THEORY-tmp6yl09"],"after":["THEORY-2641"]}
]
```

Save that mapping as `lineage.json` and use checkouts of the two pinned
[Nucleation revisions](https://github.com/dmarx/Nucleation/commit/44ca87077b4f7766f425fb6334bf59cd4f77aa4b).

```sh
python -m luria_substrate.native_import /path/to/before /tmp/observations.db \
  --namespace dmarx/Nucleation --source-ref 0a811991cd7bf27cca1cc8dc6c166011baa18139 \
  --code ARG-tmpiypc1 --code CLAIM-tmpu0paj --code THEORY-tmp6yl09
python -m luria_substrate.native_import /path/to/after /tmp/observations.db \
  --namespace dmarx/Nucleation --source-ref 44ca87077b4f7766f425fb6334bf59cd4f77aa4b \
  --code ARG-319 --code CLAIM-1993 --code THEORY-2641 \
  --mapping lineage.json --expected-head 1
```

Retry the second command with the current head, 2. It reports an idempotent
result if the digest and mapping match the recorded observation. A changed
digest or mapping under the same ref is a conflict. Ref labels remain
caller-supplied. For historical inspection, call
`snapshot_import.snapshot_manifest(record, namespace, source_ref)` and
pass the entries in `documents` and `document_revisions` to
`native_import.recover_source_revision`. Each manifest also points directly
to its immutable configuration fragment.

Both pinned observations matched Clingo on six held tuples and preserved
three direct assertions and six outside-sample reference rows. All three
document identities continued, and all six source occurrences matched
their original bytes after reopening the database. Synthetic tests also
exercise lost and newly resolved references, reuse, withdrawal, split,
merge, supersession, stale leases and candidate rollback.

Reconciliation requires a ledger from a fresh import with this version.
It refuses independently edited records. The pilot regenerates reference
observations for every snapshot and retains their previous revisions.
Reconciliation stages an independently verified disposable import before
writing the target. Cost and memory at corpus scale remain unmeasured.

## Decisions still open

Bounds (outside the governed plan), uniqueness, group rules, in-force and
successor policy, and historical standing transitions remain outside
native enforcement. Declared defaults are recorded on field definitions.
Full configuration includes, derived-field rules, patterns, chains, views,
prose citation occurrences, journals, fragments and remote resolution are
outside the translation. The importer retains derived readings from the
upstream snapshot. Automatic identity matching, reconciliation with
independently authored native edits and retrofitting older snapshot ledgers
remain open. The native database is independent of the project's
collaboration journal.
