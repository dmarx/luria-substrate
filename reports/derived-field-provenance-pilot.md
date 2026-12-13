# Derived field provenance pilot (#140 / proposed REQ-037)

Pinned upstream luria/derive.py resolves a template against written
frontmatter, optionally on one referenced document. No chained derived
fields. A lone replacement returns the original value (including list),
not its stringification. A written derived field is a finding, not an
override. The native pilot deliberately preserves raw output assignment
separately and never overwrites it. It does not implement the upstream
arbitrary format template vocabulary or implicitly promote REQ-037.

The fixed project plan has five rules corresponding to THEORY local
primary_topic and first-source published, NOTE paper's published,
primary_topic and ordered tags. Uses native reference identities and
ordered term lists rather than source code strings. Rule identity is
(type, output field); the rule configuration is versioned in the plan.
Per rule/subject evaluation records schema revisions, exact subject and
source revisions and authored field reads (including missing and index).
Distinguish derived, missing, blocked (schema/reference unavailable),
and inadmissible (shape/type/vocabulary) results. Ordered values preserve
duplicates and first position even when inadmissible. No defaults,
automatic authored override, effective recursive reads, or general
arbitrary expression language. The output's vocabulary is independently
tracked; validity of authored assignments remains separate ontology
findings. Strict native reference cardinality is deliberate: this is not
a claim of full upstream edge-case equivalence. Exact null and empty
list are distinguishable; the upstream scalar absence convention is
tested separately by the source oracle.

Tests use the pinned THEORY-1005/NOTE-1174/LIT-1554 shapes with synthetic
native identities. Reorder source and tags, source-only edits, written
conflict, vocabulary admission, empty/missing, withdrawal, wrong type,
cycle-shaped reference, schema withdrawal, veto/reopen and incompatible
plan across three formats. The derived-value relation is maintained and
inspectable; native query-language consumption and first-class authored
rule revisions remain open.

Separate full scoped corpus experiment compares effective THEORY/NOTE
values from raw YAML against upstream Adr.meta for the five exact
declared shapes. Retain exact row values, authored presence, document
hashes, config and reader pins and mismatches. Dates normalize to ISO
strings only. No native import parity claim. ## Scoped corpus result

[Run 49080393252](https://github.com/dmarx/luria-substrate/actions/runs/49080393252)
passed; [exact field comparison artifact](https://github.com/dmarx/luria-substrate/actions/runs/49080393252/artifacts/16662006723).
All 13,019 independently derived cells agree with the pinned upstream
reader (12,989 present, 30 absent; zero mismatches).

| Scope | Documents | Field cells |
|---|---:|---:|
| THEORY (primary_topic, published) | 2,662 | 5,324 |
| NOTE (primary_topic, published, tags) | 2,565 | 7,695 |

THEORY-1005 resolves representation-learning and 2024-06-17.
NOTE-1174 resolves the same topic/date and the full ordered tags
[representation-learning, causality, anthology-candidate].
All five example output fields lack authored assignments. The artifact
retains every typed cell and source document hash, including absence.
This verifies the bounded independent source interpretation, not native
corpus parity, arbitrary derivation templates or requirement satisfaction.
Native mutation suite is separately verified by regular CI.
