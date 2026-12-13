# Incremental realization

See the [system architecture](architecture.md) for the surrounding layers.

Phase 8 adds RealizationRecord, an opt-in computation plan layered on
OntologyRecord. Live views are maintained derived results, not frozen
documents. Captures are immutable native compositions with an exact
realization manifest and original text-fragment provenance.

## Compose a reusable prompt or manuscript

    from luria_substrate import RealizationRecord, Segment, Placement

    with RealizationRecord("knowledge.db") as record:
        tx = record.transaction(actor="editor", reason="Define prompt")
        instruction = tx.create("type", code="INSTRUCTION")
        active = tx.create("term", code="Active")
        heading = tx.fragment("Instructions:\n")
        rule = tx.fragment("Preserve attribution.\n", type_id=instruction,
                           standing=active, code="RULE-001")
        query = tx.define_query(kind="fragment", standing=True, order="code")
        selected = tx.bind(query, {"type": instruction, "standing": active})
        section = tx.view([Segment.query(selected)])
        prompt = tx.view([Segment.follow(heading), Segment.follow(section)])
        tx.commit()

        print(record.preview(prompt).text)
        tx = record.transaction(actor="editor", reason="Freeze prompt for use")
        captured = tx.capture(prompt, code="PROMPT-001")
        tx.commit()
        print(record.realize(captured).text)
        print(record.capture_manifest(captured))
        print(record.freshness(captured))

Queries, query bindings and views are native versioned identities. The
query language in this phase is deliberately small: a required type
parameter, optional standing parameter, optional exact JSON property value
parameter (field fixed in the definition), optional fragment/composition
kind filter, and deterministic ID or public-code ordering. Code ordering
uses empty string for uncoded members, then identity as tie breaker.
Only live text objects are eligible. The type, standing and filter-field
identities must be live. Exact property equality uses canonical JSON;
absence differs from JSON null. Query results are shared by every view
referencing the same binding. Separate bindings with equal parameters
are separate objects; there is no automatic interning. Empty matches are
maintained and are valid, not blocked.

A query definition change can make previously valid bindings incompatible;
these become explicitly blocked until revised. revise_query and revise_binding
replace the complete definition. This is not a general query compiler,
graph traversal language, or arbitrary Jinja execution environment.

## Nested segments and pinning

- Segment.follow(id): follow the current revision of a fragment,
  composition or another view.
- Segment.pin(id, revision): use a specific fragment or composition
  revision. Historical live revisions remain usable after withdrawal.
  A pinned withdrawn revision is blocked.
- Segment.query(binding): expand the binding's ordered current material.
  The query cannot select views, so recursion is explicit via follow.

Each segment has a view-scoped occurrence ID. Duplicate IDs within one
definition are forbidden; their descriptors are revision-scoped (not
persistent anchor identities across edits). No automatic separators
are inserted. Supply newline/heading fragments explicitly. Empty views
are allowed. Transitive indexed reads are tracked per root view partition;
nested views are traversed rather than read recursively from the derived
view collection. A cycle among reachable live views rejects the candidate,
as does nesting beyond 64 active ancestors. Blocked inputs cause the entire
view to be blocked, not partial output; traversal of other siblings
continues. A cycle hidden by a withdrawn intermediate is checked if it
is restored. Pinning a live view definition is forbidden: that would not
freeze the floating dependencies. Capture it first, then pin the capture.

The maintained preview contains exact text plus a manifest: root identity,
all visited revision pairs, resolved query bindings and ordered member
lists, and output-to-fragment intervals. A source occurrence path includes
nested segment IDs, query member IDs and original composition placement
IDs; leaf material identity/revision and placement are retained separately.
Offsets are Unicode code points. For a nested captured composition, the
capture's own manifest supplies further lineage. Manifest digests include
revision identity, so even identical text from a new revision can be stale.

## Capture, search and freshness

Capture explicitly freezes the **committed base** of a transaction.
It can be batched with other mutations, but never implicitly captures
those staged changes. The expected-head lease prevents a stale capture
from publishing. A capture is an immutable composition with fresh
placement IDs and an additional manifest recording base commit, view,
digest and source correspondence. Its text can be searched with existing
FTS5, selected, annotated and used as a pinned input to another view.
Live preview text is available via preview and view_text; it is NOT added
to FTS5 until captured. Captures do not duplicate original fragments.
They cannot be revised or withdrawn through this prototype; create a
new capture instead. They remain graph-addressable native objects.

freshness(capture) is maintained as fresh (exact preview digest matches),
stale (successful preview differs) or blocked (source view unavailable).
It is a comparison against the current view, not a policy about whether
the historical artifact remains usable. A capture never changes when
its view changes. Captures of the same view at different commits remain
independently attributable. A source change in the same transaction as a
capture can make it immediately stale, correctly reflecting base semantics.

Four maintained collections integrate with the kernel: query_result,
view_result, view_text, capture_freshness. Membership changes including
previously empty results invalidate consumers. View text is separated
from full provenance; identical text with different sources changes
view_result but does not change view_text. Unrelated revisions need not
reevaluate queries or views. A changed nested input may reevaluate all
root partitions that depend on it. This is tracked recomputation, not
a fully differential recursive evaluator. Each capture freshness partition
is keyed by composition, and ignores ordinary compositions. The
existing transaction-local FTS updates include newly created captures,
and rollback covers them and all derived results.

## Limits and follow-up

New definition kinds are not classifiable in this first plan; they may
have public codes and participate in graph relations. They use native
revision history and lifecycle operations. Query selectors use exact
structural types, not inheritance; the version 2 expressions below extend
selection over explicitly declared type partitions. Live view plans cannot be searched or
annotated as text revisions directly; use captures. A preview is not
an authoritative artifact or a guarantee of semantic correctness.
No template interpolation, generated prose, source ranking, general
graph queries, historical live-view recomputation, cross-database
transclusion, plan migration, or Nucleation native-scale measurements
are provided yet. Existing Record, TextRecord and OntologyRecord
databases retain their separate plans. No new runtime dependencies.


## Version 2 composable predicates

The legacy definition and manifest contract remain readable unchanged.
New queries use define_expression_query / revise_expression_query with a
finite union of declared structural type parameters. Only non-withdrawn
fragments and compositions are eligible (same live semantics as legacy;
supersession alone does not withdraw an object). No implicit whole-record
universe. Type identities are explicit, not inferred from current results.

    q = tx.define_expression_query(
        kind="composition", order="code",
        types=["decisions", "principles"],
        parameters={"decisions": "type", "principles": "type",
                    "active": "term", "wanted": "json"},
        where=["and", ["standing", "active"],
               ["or", ["absent", field_id],
                      ["not", ["eq", field_id, "wanted"]]]])
    binding = tx.bind(q, {"decisions": decision_type, "principles": principle_type,
                          "active": active_term, "wanted": None})

Parameter declarations are exactly the names used in the universe or
predicate; type/term parameters are canonical identity strings, JSON
parameters are exact canonical JSON. Operators (JSON lists) are:
and/or with at least two children, not with one child, type/standing with
a parameter name, present/absent with a field ID, eq with field ID and
JSON parameter name. Property presence means authored property exists;
no default materialization. Missing is distinct from null, false, zero,
empty string/list/object; NOT eq includes missing, while present AND
NOT eq excludes it. Negation is set complement within the candidate
universe, not contrary evidence. No arbitrary executable expressions.

Every referenced type, term and field is checked even on an empty
universe or a logically irrelevant branch. An unavailable definition
blocks the binding. New malformed bindings or definitions reject
transactionally; unchanged bindings made incompatible by definition
changes block until repaired. All branches are evaluated with tracked
indexed reads; no short-circuit surprises. Empty property/type reads
are dependencies. Candidate membership uses the existing type index
and ordering uses public code with identity tie-break or identity alone.
A changed predicate read can recompute the binding without changing its
result or downstream view. Manifest keeps exact query/binding revision
and ordered members; computational reads are not extra semantic premises.

Documentation and scoped evidence consumers check the entire declared
type universe, not the currently matched subset; widening a universe
cannot evade local scope rules by adding a predicate excluding forbidden
types today. This is scope validation, not access control.

The version 2 expression increment changed the query_result operator
from version 1 to version 2. Existing SQLite plan files require explicit
verified copy migration (or journal materialization), not in-place open. Legacy query results/capture digests remain
unchanged on rebuild. No new physical index or runtime dependency.
Evaluation is per binding over its candidate types, not a general query
optimizer; relational/derived facts and non-text result identities are
separate increments (#56/#57).

## Version 3 one-hop relationship predicates (#56)

Use version=3 explicitly on define_expression_query/revise_expression_query.
The candidate universe and version 2 semantics are unchanged. Additional
parameter kinds are predicate (a live predicate definition) and identity
(an existing identity, which may be withdrawn). Additional expressions:

    ["outgoing", "predicate_parameter", endpoint_expression]
    ["incoming", "predicate_parameter", endpoint_expression]
    ["identity", "identity_parameter"]
    ["lifecycle", "live" | "withdrawn" | "superseded"]

Endpoint expressions use the same Boolean, type, standing and property
operators, but cannot contain another relationship traversal. A relationship
matches if at least one distinct asserted edge has a matching endpoint.
Endpoints can be any native kind. The endpoint's current revision is read,
including withdrawn/superseded revisions, so an assertion to a retired
premise can still be discovered. To select only live evidence use a live
endpoint condition. A withdrawn predicate blocks even a negative query;
there is no automatic withdrawal of independent assertions. A superseded
endpoint has successor identities, while a withdrawn endpoint without
successors is classified withdrawn. Lifecycle is not standing.

For example, absence of any explicit evidence assertion to a live endpoint:

    where=["not", ["outgoing", "evidence", ["lifecycle", "live"]]]

All outgoing/incoming equality keys, including empty sets, and each
visited endpoint's current revision are tracked. No short circuit across
witnesses. Duplicate relation assertions collapse to one edge; changes
that leave the edge set and ordered membership unchanged do not change
the query result manifest. It records the selection, not witness proof or
semantic reliance. Endpoint revision edits conservatively reevaluate the
binding even if irrelevant to the predicate; no corpus-wide performance
claim. No recursion, witness output, path search or general joins. A
predicate with no matching live evidence does not prove an unjustified
choice. Review the missing evidence candidate.

The query_result operator is version 3 with two extra declared reads.
Exact v1 and v2 built-in realization manifests are recognized for verified
copy migration; no in-place plan change or new physical index.


## Version 4 identity-result review queries (#57)

Version 4 is explicit: use define_expression_query(version=4,
kind="annotation" or "entity", ...) with a finite union of declared
structural types. The result has result_kind="identities", ordered members
and rows (id, kind, revision, commit, review). It is not a text query.
Use record.identity_results(binding) or query_result(binding), not a
Segment.query transclusion. A new text view referencing a v4 binding
rejects even if the result is empty; a previously valid view whose query
is revised to v4 blocks. Legacy text query result shapes are unchanged.

V4 adds annotation-only predicates:

    ["anchor-state", "stale-mappable"]
    ["pin-state", "premises", "relation_parameter", "stale"]

Anchor states mirror annotation_review: current, stale-mappable,
stale-unmapped, blocked, retired. The fact records the pinned selection,
current target/layer revision refs and candidate (if any). Candidate
placement continuity is not semantic approval. Pin-state explicitly
selects a key of the annotation's JSON value and a typed predicate
parameter; no project layer, type, key or predicate is implicitly known.
The value must contain a nonempty list of distinct [identity, revision]
pins, each available at the annotation revision. Distinct asserted edges
must match the pin identities. The fact includes exact reviewed and
current revision/commit refs, the predicate ref and edge identities.
Malformed or mismatched pins are blocked rather than treated as current.
States are current, stale, blocked and retired; valid retired annotation
pins are reported retired. An unavailable predicate definition blocks
the entire binding, as in v3. Withdrawal and supersession of an endpoint
block a valid pin; differing live revisions are stale, even if text is
identical. Neither state automatically repins, reanchors or withdraws
anything.

Queries combine these predicates using Boolean expressions and the
existing v3 one-hop operators. Review facts are derived within maintained
query partitions through tracked revision and edge reads, not copied into
native properties. All referenced predicates are validated up front and
all branches evaluated. Selected rows include computed facts; a change
in their revision provenance changes the query payload even when the
selected identities do not change. Only live-classified candidates are
enumerated (withdrawn identities excluded by the existing type index;
superseded identities remain available until withdrawn). An explicit
retired predicate can select superseded annotations. A withdrawn
annotation is still available via its historical revision/read-time
assessment, not via this live identity universe. No implicit all-history
queue or standalone maintained review-fact index. Non-text publication
and project-specific composition of review obligations are the next
consumer increment (#58); whole-record columnar query payloads preserve
the identity result JSON as-is.

The query_result operator now has version 4 and an additional
revision_of read. Migrate from exact prior v1/v2/v3 built-in manifests
by verified copy or rematerialize from the journal. No in-place upgrade,
new physical index, arbitrary policy code or general non-text projection.


## Version 5 relationship-derived type domains (pilot #119)

A text expression query may explicitly combine exact type parameters and
relationship-derived type selectors:

    q = tx.define_expression_query(
        version=5, kind="composition", order="code",
        types=[["reachable", "root", "p", "incoming", "transitive"]],
        parameters={"root": "type", "p": "predicate"},
        where=["all"])
    binding = tx.bind(q, {"root": commitment_type, "p": subtype_predicate})

Each reachable selector follows distinct asserted edges in the declared
direction (incoming or outgoing) through nonwithdrawn structural type
definitions only; direct follows one edge, transitive computes reachability.
The root is excluded even in a cycle; include it explicitly as another
exact selector if desired. Union semantics deduplicate types and instances.
A non-type or withdrawn endpoint is not traversed; restoration reopens its
path. As in prior type selection, supersession alone does not withdraw a
type. The root and predicate must be available even when no types match.
All visited adjacency keys (including empty keys), endpoint availability
and reachable type membership keys are tracked. Cycles terminate using
visited identities, with no arbitrary depth limit. This is recomputation
per affected binding, not differential recursive maintenance.

The v5 text result adds sorted candidate_types to the existing result
manifest; a change in domain even with no members changes provenance.
No path/witness proof, inferred ontology, inheritance or automatic
subsumption is implied. Existing v2-v4 shapes and payloads are unchanged;
v5 retains v3 one-hop filters and adds ["all"] for an unfiltered domain.
Nested general endpoint expressions, identity-result dynamic domains and
arbitrary graph joins remain outside this pilot.

Documentation and restricted context evidence consumers require a
conservative static candidate type bound. The #122 scope guard explicitly
allows only recognized legacy and v2–v4 exact-type shapes. It rejects all
v5 shapes, even exact-only selectors, until a separate static-scope
contract is reviewed. Unrestricted view publications may consume v5.
A future explicitly bounded dynamic domain would need separate semantics
and tests. These checks are scope validation, not an access-control policy.

The callback-based walk in `luria_substrate/reachability.py` is derived from
the worklist evaluated in OBS-051. The evaluator owns live-type filtering
and tracked adjacency reads; traversal itself is independent of the query
language and physical store. OBS-052 and OBS-053 motivate retaining
partition-local reads and measuring sharing before introducing maintained
intermediate relations. No query optimizer or new runtime dependency is
introduced. The real-project acceptance test stages the candidate query
and publication in a disposable copy, not the authoritative journal.

The query_result operator is version 5 with unchanged declared reads.
Exact built-in v4 manifests are recognized for verified copy migration
alongside earlier versions; journal replay retains prior query semantics.


## Version 6 connected relational row queries (pilot #126)

Use a separate structured result, not implicit text selection. For example:

    q = tx.define_relational_query(
        variables={"c": "claim", "g": "argument", "p": "claim"},
        parameters={"claim": "type", "argument": "type",
                    "concludes": "predicate", "rests": "predicate",
                    "rejected": "term"},
        edges=[["g", "concludes", "c"], ["g", "rests", "p"]],
        filters=[["g", "not-standing", "rejected"]],
        project=["c", "g", "p"])

Bind the named parameters to native type, predicate and standing identities.
Every variable has an exact live structural type. Every edge is a distinct
asserted triple, with repeated variables enforcing identity equality; all
edges and filters are conjunctive. Variables must form a connected graph
(single-variable selection is allowed). No implicit Cartesian product,
recursive predicate, arbitrary Boolean join expression or inferred edge.
The v6 `not-standing` spelling is retained solely for saved definitions
and callers using v6. New expressions should use the compositional v7
predicate contract below. A missing standing is not identical to a named standing. Equality on an authored field uses canonical
JSON and does not treat missing as null. Withdrawn nodes do not match;
superseded but nonwithdrawn nodes remain eligible unless filtered.
All declared input definitions must be available even if no rows match.

Projection specifies ordered named identity columns. The result has
`result_kind: rows`, columns (name, kind, bound type) and ordered rows of
revision-specific native references, sorted by projected identity tuple.
Distinct tuples collapse duplicate assertion support and repeated join paths.
Project an intermediate ARG to preserve each argument witness; project
only c,p to obtain the distinct derived pair, which survives loss of one
of two witnesses. Assertion-level identities and proof paths are outside
this increment. No automatic standing or truth inference. Row queries are
not text views and cannot supply restricted textual publication scope.
Existing v2–v5 and identity-result manifests retain their previous shapes.

The pilot evaluates each affected binding with a deterministic keyed walk
starting in the lexicographically first variable's type partition, then
following declared connected edges. Reads go through the kernel Reader;
there is no shared answer cache, optimizer, or new runtime dependency.
Exact v5 manifests are supported by verified-copy migration; the query
operator is version 6. This is a bounded first logical contract, not a
claim that #126's full acceptance or Nucleation parity is established.


## Version 7 compositional predicates and bounded relational absence (pilot #128)

Use the same Boolean expression nodes for both positive variable filters and
anti-join witness filters, following the native text-predicate grammar:
`["standing", term_param]`, `["eq", field_id, json_param]`,
`["present", field_id]`, `["not", expression]`,
`["and", expr1, expr2, ...]`, and `["or", expr1, expr2, ...]`.
Negation is a unary operator, not an operator-name prefix. Conjunction and
disjunction require at least two children; the validator visits every branch.
Each positive filter is a pair of variable name and predicate expression:

    filters=[["g", ["not", ["standing", "rejected"]]]]

Use explicit `version=7` even without an anti-join. Supplying `absent` also
selects v7. Calls omitting both version and absent retain v6 behavior for
API compatibility. V6 definitions retain their exact old syntax and
results; v7 rejects `not-standing` rather than introducing an alias.

Boolean complement is within the already eligible exact live structural
type. It cannot make an unavailable input, wrong-type or withdrawn object
eligible. Equality with null is false for a missing field; consequently
`not(eq(..., null))` includes missing fields. Use
`["and", ["present", field], ["not", ["eq", field, "value"]]]`
to require a present nonmatching value. A missing standing is distinct
from a named standing. Unavailable declared type, predicate, term or field
inputs block the binding before any Boolean evaluation, including empty
candidate universes and branches with a true sibling.

Relational absence is a separate, bounded anti-join over already bound
positive assignments, not a negated standing predicate:

    absent=[{"anchor": "reading", "predicate": "grounds",
             "direction": "incoming", "type": "claim",
             "filters": [["not", ["or", ["standing", "rejected"],
                                        ["standing", "superseded"]]]]}]

This retains a row iff no nonwithdrawn adjacent witness of the declared
exact type satisfies all witness predicates. Several clauses are
conjunctive; using one per eligible relation/type alternative expresses
absence of their union. Empty witness filters admit every live witness
of the specified type. A witness filter may negate a predicate; the
anti-join itself still means no eligible witness exists. No implicit
remote resolution, arbitrary nested not-exists, recursion through
negation, derived edges, unbounded candidate universe, or epistemic claim.

All adjacency and candidate revision reads are tracked, including empty
adjacency. Witness exchange can keep the answer unchanged but replace the
read set. A reading without a qualifying user is not the same as a reading
with users but no primary line; the latter needs ordered multivalue
selection (#129). This increment does not reproduce that full view.
Version 6 definitions retain their previous result semantics and migration
recognizes exact v6 physical plans. No general Boolean join expression
across multiple variables is introduced.


## Version 8 authored value expressions and membership (pilot #129)

Version 8 retains the v7 Boolean tree, typed positive pattern, bounded
anti-joins and identity-row result. It makes the operands of equality,
presence and membership explicit value expressions rather than adding
special predicates for every field selection mode:

    filters=[["c", ["and",
        ["in", ["param", "line"], ["vocabulary", "lines"]],
        ["eq", ["at", ["field", line_field], 0], ["param", "line"]]]]]

Use `["in", ["param", "line"], ["field", line_field]]` instead of equality
at position zero to select any authored occurrence. `field` reads only
raw authored properties; it never manufactures defaults or derived values.
`param` reads a bound JSON or term parameter. `at` selects a nonnegative
integer index of a list, without filtering its elements or renumbering
positions. Missing field, wrong shape and out-of-range index yield a
missing sentinel, not JSON null. `present` tests for a value, including
explicit null. `eq` compares canonical JSON and is false if either operand
is missing. `in` tests canonical equality against an authored list (not a
scalar or string); duplicates do not duplicate the row.

`["vocabulary", name]` is a separate unordered set operand, permitted
only on the right of `in`; the named parameter has kind vocabulary. The
set contains the declared live term identities. No positional access,
implicit coercion or automatic vocabulary filtering of an authored list.
A live term not in the vocabulary is not a member, and a withdrawn
bound term or vocabulary blocks evaluation even on an empty domain.
Field availability is checked, but the field expression deliberately
inspects raw authored values, not effective values or contract findings.
Negation complements these predicates within the eligible live typed
domain. Vocabulary changes are tracked even without document revisions.

V8 requires explicit value expressions for eq/present; v6/v7 retain their
prior shapes and meanings. No new access paths are required, and exact
v7 plans migrate through verified copy. This is a predicate increment,
not vocabulary enumeration as output, scalar projection, grouped rows,
reference traversal or independently addressable derived fields (#140).


## Version 9 authored relation composition (pilot #127/#134)

Define reusable finite composition over native row bindings. Example:
```python
parameters = {"direct":"query_binding", "derived":"query_binding", "claim":"type"}
expression = ["reach", ["union",
    ["input", "direct", [["c","claim"],["p","claim"]]],
    ["project",
        ["input", "derived", [["conclusion","claim"],["premise","claim"]]],
        [["c","conclusion"],["p","premise"]]]]]
q = t.define_composition_query(parameters=parameters, expression=expression)
b = t.bind(q, {"direct":direct_binding, "derived":derived_binding, "claim":claim_type})
```

An input selects declared named identity columns from a live row binding;
extra source columns are allowed, reorder is compatible, wrong type or
missing column blocks even when no rows exist. Type names are explicit
parameters; union requires identical ordered named schemas using the
same declared type parameters. Project selects/renames columns, taking
a distinct identity-tuple set. Reach consumes a binary relation whose
columns share a declared type, computes proper transitive reachability
(excludes self even through cycles), and returns the same column schema.
Empty adjacency has an empty reachable-pair set. No inference about
truth or standing; no implicit Cartesian join or path proof.

Nested composed inputs evaluate through the same tracked Reader as the
root, not through the query operator's own result relation. Each root has
its own complete transitive dependencies and local evaluation memo;
no shared cross-root cache or dynamically reordered physical DAG.
Authoring syntax is bounded to 32 expression levels / 256 nodes, and
evaluation to 32 binding levels / 128 bindings (including root).
A cycle in the live dependency graph blocks the binding, with an
identity path diagnostic; it is not recursive fixed-point semantics.
Live definition/interface changes may block existing consumers without
invalidating the authored objects. Restoring an input repairs the result
via tracked dependencies. Structural invalid syntax is rejected on write.

Result rows carry current identity revision references. Each direct input
also has a named manifest with binding/query identities and revisions
and the canonical full input-result digest (including nested manifests).
This retains observable upstream changes even when projected identities
remain unchanged. Full upstream witness rows remain addressable at
their source; a digest is not a witness or a historical capture.
V9 remains inadmissible to text views and conservative restricted
candidate scope. Exact v8 physical plans migrate by verified copy.
This semantic baseline does not yet share intermediate results across
binding partitions. Measured fixed-DAG benefits from #141/#145 cannot
be attributed to it. Aggregation, scalar output, ordering and structured
capture will build on separately explicit contracts.


## Version 10 grouped distinct identity counts (pilot #130)

Version 10 extends the composition tree with an explicit group universe
and one distinct-count aggregate:

```python
expression = ["group-count",
    ["input", "groups", [["g", "group_type"]]],
    ["input", "contributors", [["g", "group_type"], ["m", "member_type"]]],
    ["g", "m"], "count"]
q = t.define_composition_query(version=10, parameters={
    "groups":"query_binding", "contributors":"query_binding",
    "group_type":"type", "member_type":"type"}, expression=expression)
```

The universe must be one named identity column. Contributors must contain
the same declared group column/type and a distinct member identity column.
Extra contributor columns can retain witnesses; each member identity counts
once per selected group regardless of witness multiplicity. Groups without
contributors emit zero; contributors outside the universe produce no
additional group. A blocked universe or contributor is not an empty
relation. Count results have an identity column and an integer column.
An input can declare an integer column using `["count", ["integer"]]`
(the list marker is distinct from any identity type parameter named
"integer"). Project and union work on both cell kinds, with identical
named typed schemas required for union. Reach still requires identity
columns. No implicit coercion between identity and scalar domains.

The `aggregates` manifest retains each group-count occurrence's expression
path and exact group/member revision references. It includes empty groups.
Projection of aggregate output does not discard those contributions.
Source binding manifests/digests remain separate and pin the original
witness-bearing answer; this is not a standalone historical capture.
V9 output is unchanged (no aggregate manifest). This initial count
operator supports one exact declared member type per count, not arbitrary
mixed-type identity union, arithmetic, arbitrary scalar projection,
sum, count of occurrences, vocabulary enumeration, sorting or top-k.
The same root-local evaluation contract and limits apply. Verified copy
recognizes the exact v9 plan. This is a semantic baseline, not a claim
of shared aggregate maintenance or satisfaction of all REQ-030 criteria.


## Version 11 typed scalar projection and ordered results (pilot #131)

Extend a finite composition with named scalar columns, then explicitly
order the resulting rows and optionally take the first k. Example:
```python
source = ["input","leads",[["lead","lead_type"]]]
keys = ["extend",source,[
    ["priority",["number"],["fallback",
        ["as","number-or-bool",["field","lead",priority_field]],
        ["param","default_priority"]]],
    ["urgency",["integer"],["fallback",
        ["ordinal",["field","lead",urgency_field],["high","medium","low"]],
        ["param","default_urgency"]]],
    ["code",["text"],["as","text",["code","lead"]]]
]]
expression = ["take",["order",keys,[
    ["priority","asc"],["urgency","asc"],["code","asc"]
]],["param","limit"]]
```

Here default_priority, default_urgency and limit are JSON parameters,
leads is a query_binding parameter and lead_type a type parameter.
`extend` retains original columns and adds distinct named integer,
number or text columns. `field` and `code` read the current revision of
an identity column (which must agree with its row reference); `column`
reads a scalar column, `param` a JSON parameter, `at` an unfiltered
nonnegative list position. `as` explicitly tests scalar type, returning
missing on mismatch; number excludes bool unless number-or-bool is
requested, which converts bool to 0/1. `ordinal` maps a text value to its
position in a declared ordered list or missing. `fallback` selects the
first nonmissing value, not the first truthy value. JSON null is present
until an explicit type test rejects it. If an extended value is missing
or has wrong shape for its declared output type, the result blocks,
rather than silently removing a row. Every field dependency is validated
even on an empty selection. All fallback operands are tracked.

Inputs can declare number/text columns using the same list-marker syntax
as integer. Canonical scalar equality preserves 1 versus 1.0 as distinct
number cells; ordering compares numeric values, then the canonical full
tuple breaks ties. Text compares Unicode code points. Identity ordering
compares identities, not mutable public codes. Order is permitted only
at the result boundary or directly beneath root take. Take requires an
explicit order and a nonnegative integer JSON limit (including zero).
Subsequent input consumes the selected row set, not inherited ordering;
a downstream ordered answer must specify its own order. V9/v10 results
and verified migration are preserved. This is not arbitrary arithmetic,
implicit coercion, derived values, nested ordered bags or physical
top-k indexing. Shared key/selection maintenance remains a separate
performance investigation.


## Declared row interface (read-only, #134)

`record.declared_query_schema(binding)` returns the current definition and
binding revision pins, language version and ordered typed columns for a
native structured-row query. It shares the composition validator's
symbolic schema inference and the relational projection descriptor.
It does not read or evaluate source result rows. Structural identities
must exist with the declared kind, but need not be live. The declaration
remains discoverable when evaluation blocks on withdrawal, cycles,
incompatible upstream columns, or unavailable schema inputs. An
incompatible *local* parameter binding cannot resolve its declaration
and raises InvalidMutation. A text or v4 identity-result query is not
a row query and is outside this interface. A declared schema is not a
candidate-scope guarantee, availability assertion, or evidence that a
row satisfies a predicate. No new language version, result shape,
physical operator plan or migration. Compare declared and actual schemas
for successful results including empty answers; use the ordinary
query_result diagnostic for blocked answers.


## Structured row publication profile

A version-2 publication specification may opt into unrestricted
`scope: "rows"`, with ordered sections of
`{"title": "...", "binding": binding_id, "passages": {"column": null}}`.
A passage value is null for complete material or a nonempty Unicode
interval [start,end]. The binding must be a native query binding;
availability and row interface compatibility are checked at selection,
not inferred from current membership. A blocked or incompatible section
fails publication, while a successful zero-row section renders an
explicit empty message. No context-scope domain guarantee is implied.

The bounded attributed selection adapter is now reused in the native
publication profile. The profile metadata in the artifact manifest
retains the complete structured result and upstream answers, row/column
occurrence paths, revision-specific source slices and selection digests.
Text and HTML consume one selection; renderer configuration never
performs queries. Repeated selected material occurrences are retained
in the text/structured selection even when reference navigation is
deduplicated. This initial profile requires at least one selected
material column; it is not a general scalar-table renderer or nested
row rendering language. Machine-readable selection is in the manifest,
not a new standalone JSON format. Historic fragment captures retain
their earlier pilot convention; no new capture kind or store plan.
