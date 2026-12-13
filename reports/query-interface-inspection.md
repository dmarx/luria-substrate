# Query interface inspection (#134)

A collaborator needs to distinguish declared input contract, live bound
values, observed output interface and transitive authored dependency
graph. This bounded read-only adapter inspects one coherent record
snapshot. It never executes an alternate evaluator and never invents
the schema of a blocked result from rows that happened to be returned
earlier. Successful empty row results still have a schema. It reads
current definition/binding revisions, parameter names/kinds, missing
and extra parameters, maintained result status/diagnostic, schema,
count, digest and input manifests. Static candidate scope is reported
only when the existing conservative helper accepts a successful
binding; unknown is not empty scope and is not an authorization claim.

The graph follows declared query_binding parameters, retains repeated
parameter edges, includes blocked/withdrawn source definitions, and
reports cycle witnesses. It is not a graph of physical Reader accesses
or semantic warrants. Traversal has explicit node limit and omitted
frontier; no acyclicity claim for truncated graphs. A direct consumer
inventory scans authored bindings, including withdrawn ones, without
creating a hidden index. No change to execution or query version.

Independent test expects exact graph edges, maintained answer schema,
revision pins and digest on all formats; empty results, first member,
incompatible upstream rename, cyclic dependency and recovery,
withdrawal/restoration, veto and reopen, truncation and read-only
behavior. Existing v8-v10 baseline; later v11 scalar result schemas
are data, not another hardcoded column interpretation.

## Commitment investigation

REQ-028 covers declared dependencies/recursion semantics, REQ-035
covers independently verifiable versioned results, REQ-034 covers
structured consumer provenance. These motivate this read interface
without assuming a new commitment to a particular inspector UI.
A remaining gap is a **declared output schema independently of a live
answer**, especially when a consumer is blocked. The present adapter
exposes the authored syntax and observes only a successful answer's
schema, not a statically resolved contract. Investigate reusable schema
inference and compatibility checks before proposing a new requirement;
avoid a second validator that can drift from the evaluator. A broader
explainability obligation or resource policy is not adopted here.
Results pending Actions.
