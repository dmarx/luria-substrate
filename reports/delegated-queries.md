# What an external query engine can safely own

**Delegate the computation of a partition. Keep its invalidation and commit in
Substrate.** SQLite and Clingo both evaluated recursion, a join and an absence
test over the project's own graph. The constraint on reuse is that each
partition must account for every input that can change its observable answer.
Two correct engines can do that with different read sets.

The [first experiment](query-reachability.md) delegated only transitive closure.
Here the engine also decides which evidence targets to inspect and when it can
stop. The [adapters](../project/delegated_queries.py), [verification
driver](../project/delegation_probe.py) and [raw results](delegated-queries-results.jsonl)
are research artifacts. No saved query, native plan or dependency requirement
changed.

## A query that exercises the boundary

For a fixed decision, follow live `depends-on` links through live nodes.
Return each reachable premise and its current revision if it has **no live
target of a direct evidence assertion**. Exclude the root even on a cycle.
The recursive stage deduplicates by identity. Checking for a witness happens
after traversal, so a supported premise can lead to a premise without evidence.

For this experiment a withdrawn or superseded object is unavailable. An
unavailable seed gives the empty set. Predicate IDs are fixed and assumed
available. Multiple assertions can support one edge. The query ignores
standing, origin links, indirect evidence, and the quality of any source. It
is a diagnostic inspired by [#58](https://github.com/dmarx/luria-substrate/issues/58).
It does not change the existing evidence-gaps definition or adjudicate a claim.

Replaying native head 108 gave **23 decision–premise pairs across 13 decision
roots**, involving six distinct premises. For example ADR-001 reaches DP-001
and DP-002, each at revision 1 and without a live direct evidence target.
The JSONL records the root list, exact pairs and revisions. All three
callback implementations agreed with a separate scan of current payloads.

| How the engine gets data | Registered keys summed across the 13 root evaluations |
|---|---:|
| Python sqlite3, recursive UNION, JSON table functions and NOT EXISTS | 238 |
| SQLite through APSW read-only virtual tables and the same SQL shape | 238 |
| Clingo callbacks at grounding, positive recursion and stratified negation | 288 |

Each count sums distinct path/key pairs per evaluation, so a shared key can
count once per root. SQLite stopped after a successful witness in the tested
plan. Clingo grounded more alternatives. Waiting for exactly one complete
model matters for negation. The positive-ground-fact shortcut in the previous
pilot is inappropriate as a general answer API.

## The reuse condition

Let D be the logical reads during one completed evaluation, including empty
lookups. For fixed versioned code and arguments, reusing its answer on another
snapshot is safe if equality of every response in D implies equality of the
whole observable result. This is a sufficient condition. A change to a read
can leave the answer equal.

For a deterministic evaluator with no hidden inputs, replay the computation
conceptually up to its first differing observation. Every earlier response
was identical, so the next request must be identical too. That request
was in D. If its answer is also unchanged, there can be no first difference.
With multiple legal physical plans, the old execution must still be valid and
all legal plans must have the same observable semantics. Unordered LIMIT,
unstable tie breaking, hidden clocks, stale engine state and ambiguous model
selection break those assumptions. Engine or rule changes need versioning
and revalidation.

This argument explains why early exit can be sound. If S and T both support
a premise, SQL can stop at live S. Withdrawing T leaves S available. When S
later disappears, its registered liveness read changes and reevaluation
discovers the current state of T. If the product instead returns **all**
witnesses, losing T changes the product immediately. The early-exit query
would be the wrong specification. A read set is neither an explanation of
why a premise holds nor a list of all supporting assertions.

The model resembles dynamic dependencies and verifying traces in
[Build Systems à la Carte, §4.2.2](https://www.microsoft.com/en-us/research/wp-content/uploads/2018/03/build-systems.pdf).
Substrate's [kernel](../luria_substrate/kernel.py) uses reverse lookup on
changed logical keys. It replaces a partition's dependency set after evaluation
and propagates net changes to distinct outputs. A change in reads matters even
if the resulting rows are unchanged.

## Where an initially correct answer went stale

In a deliberately broken native extension, two roots share one premise.
The first query reads an empty evidence list. The second gets that list
from a shared cache above Reader. Both correctly return the premise.
We clear the cache **before** the next transaction. Adding the first evidence
edge still wakes only the cache owner. The borrower keeps an obsolete row.
A third query on the same second root with a private cache wakes correctly.
All three engines reproduced this failure in disposable JSON stores.

The stale object is the persisted dependency set. A cache keyed by snapshot
alone would not fix this. Cache below Reader, memoize inside one evaluation,
replay the complete logical reads into each consumer, or share a maintained
relation with its own tracked access path. A callback error must also abort
evaluation. Injected failures propagated through all three adapters. Standard
sqlite3 wrapped the exception in OperationalError.

## Bounded check of every possible reuse decision

The fixture varies seven edges (four dependency and three evidence links),
availability of two evidence targets and one premise, and a premise revision
bit. It includes cycles, multiple paths, shared evidence and two possible
witnesses. For each of 2,048 snapshots each engine runs once on a Reader over
fixture responses. An independent set expansion computes the expected answer.
Bitsets compare the observed keys against every possible destination, including
the original snapshot. These are 4,194,304 **ordered snapshot comparisons**
per engine, not millions of database commits or a representative change mix.

| Outcome | sqlite3 | APSW | Clingo |
|---|---:|---:|---:|
| Changed answer, invalidated | 2,624,640 | 2,624,640 | 2,624,640 |
| Changed answer, missed | 0 | 0 | 0 |
| Equal answer, reusable | 312,384 | 312,384 | 311,616 |
| Equal answer, invalidated | 1,257,280 | 1,257,280 | 1,258,048 |
| Separate control, missed if empty lookups discarded | 485,828 | 485,828 | 485,640 |

The control removes empty responses from the dependency check only. The
initial result stays identical. The test covers the specified set of ID and
revision pairs, not source maps, capture manifests or arbitrary rule programs.
The full scan and native operator tests share the kernel's current payloads.

## Where to split the computation

A second experiment used actual RealizationRecord extension operators in
JSON, compact and interned stores, with 16 committed steps per format plus a
validation veto and reopen. It includes withdrawal, supersession, restoration,
duplicate support, a disconnected edit, a diamond and a cycle. All five
plans matched the payload scan. Per-format results were identical.

| Plan | Evaluations over 16 commits | Sum of distinct keys per invocation |
|---|---:|---:|
| Complete snapshot copied into ordinary SQL tables | 16 | 32 broad keys |
| Single SQLite query, either adapter | 12 | 127 |
| Single Clingo query | 13 | 141 |
| Split SQL, traversal stage | 6 | 38 |
| Split SQL, per-premise evidence stage | 12 | 29 |

The snapshot plan uses just two keys, all current objects and all edges.
Even a disconnected assertion changes those inputs. This is a usable
fallback for an opaque engine that cannot call back into the reader, provided
the supplied snapshot is complete. Key counts hide bytes read and copied.

The split plan materializes reachable identities, using the existing
`ontology_live_of` projection for availability. That projection drops
superseded objects because supersession withdraws them. The kernel creates
one downstream partition per reachable premise. On the first evidence
insertion after reopen, the whole SQL plan read 12 keys. The split plan
read two keys for one premise and skipped traversal. A revision-only edit
also skipped traversal and refreshed the affected revision. Withdrawing a
premise removed its downstream partition and its obsolete dependencies.

Splitting increased invocation count and requires stored intermediate rows.
These are logical work measurements. Domain enumeration, setup, intermediate
writes, storage and commit latency would need paired end-to-end measurements
before adopting this layout. A topology edit still recomputes the full
closure for an affected root.

## Design implications

1. Keep the current versioned query definitions and scope checks at the
   boundary. A small observed read set says nothing about the largest domain
   a future edit can expose. Keep dynamic domains out of restricted
   publications unless a sound bound is available.
2. For a concrete complex query, first try fixed, parameterized SQLite using
   registered keyed functions and a private execution connection. This fits
   REQ-002. APSW's [virtual table helper](https://rogerbinns.github.io/apsw/ext.html#apsw.ext.make_virtual_module)
   is an optional way to expose typed rows without JSON. Clingo is useful
   for rule evaluation and cross-checks. Neither is needed for core use.
3. Keep each evaluation synchronous within one logical snapshot. Only expose
   declared, tracked lookups. Exhaust the result, normalize IDs and revisions,
   and let the kernel commit the new rows and dependencies together. Do not
   give authored text unrestricted SQL, arbitrary callbacks or direct Store
   access. These trusted fixtures are not a sandbox.
4. Share expensive stages via ordinary kernel relations where measurements
   warrant it. [SQLite recursive CTEs](https://www.sqlite.org/lang_with.html)
   and Clingo here recompute within a dirty partition. An engine such as
   [Differential Dataflow](https://docs.rs/differential-dataflow/latest/differential_dataflow/)
   could maintain deltas *inside* recursion. That would introduce long-lived
   state requiring an explicit protocol for commit, veto, recovery and replay.
   This experiment did not test such a protocol.

For [#119](https://github.com/dmarx/luria-substrate/issues/119) the simple
worklist remains sufficient. A stronger reason to reuse SQL is a query
combining multiple relations and absence checks like this one. A useful next
measurement is a shared premise with many consuming roots under evidence-only
edits versus topology edits, including transaction cost and provenance.

## Reproduce

Run from base `4fb73e3bea264b658210ae53156458ef673382f4` plus the two probe
modules whose hashes appear in the first JSONL row. Use an isolated environment
with SQLite JSON support. The probe imports helpers from the earlier pilot.

```sh
python -m pip install apsw==3.54.1.0 clingo==5.8.0
python -m project.delegation_probe
```

The probe uses two SQLite versions recorded in the output, so identical key
counts here do not imply a planner guarantee. The journal comparison stops at
head 108. Each maintenance row lists the number of distinct logical keys for
each invocation. Empty arrays mean no evaluation. Domain management reads are
outside these counts. The intentionally stale cache control is isolated from
both the maintained test plans and the project journal.
