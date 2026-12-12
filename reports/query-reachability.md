# Borrowing recursive evaluation for relationship-derived types

[Issue #119](https://github.com/dmarx/luria-substrate/issues/119) asks whether a
new conceptual subtype can contribute members to an existing query without
editing the binding. At journal head 107, following incoming
`conceptual-subtype-of` edges from COMMITMENT found GOAL and REQUIREMENT and
exactly the 32 member IDs of QUERY-COMMITMENTS. This read-only comparison
checked set equality. The saved query still uses an explicit union and its
predicate still names the two types.

**Recommendation for the pilot.** Keep graph access and membership expansion
in the tracked reader. Use a small worklist for transitive reachability.
[The existing variable-hop walk](../luria_substrate/luria_adapter.py) in
`hop_targets` already tracks visited nodes and a saturated path length. Consider
extracting its callback-based traversal with lower bound zero and no upper bound
when implementing #119. Preserve the adapter's bounded walks and repeated-node
semantics in its own tests. Its current input is parsed Luria paths over held
facts, so it cannot directly read native assertions. This experiment timed a
standalone worklist, not that extraction.

## What can be delegated?

All three [implementations](../project/query_reachability.py) take a root
and a function that returns adjacent live types. Substrate checks input
availability, chooses direction, looks up distinct edges, checks endpoint
liveness and expands type membership. The engine controls which nodes to visit.
Every neighbor call passes through a transaction-local Reader. An empty
adjacency list or empty membership set registers a dependency even though it
contributes no row. The engine needs no knowledge of physical tuple encodings.

| Engine | How it terminates on cycles | Additional commitments |
|---|---|---|
| Python worklist | Visited set keyed by type ID | A small iterative loop |
| SQLite recursive CTE | UNION deduplicates IDs | Scratch connection, JSON table function and Python callback per expanded node |
| Clingo 5.8.0 | Positive recursive grounding deduplicates atoms | Optional native package, grounding context and symbol conversion |

SQLite and Clingo both drove the tracked reads successfully. Neither needed a
second copy of the graph or a second traversal to infer dependencies. This
separates fixed-point evaluation from storage while keeping dependency discovery
coupled to actual reads. A black-box engine returning only final members would
lose the empty keys. No result here establishes a dependency contract for
arbitrary SQL, rule negation, path witnesses or optimizer rewrites.

**Experimental semantics.** Exclude the root even on a cycle, traverse only
live type endpoints, block an unavailable root or predicate, and treat an
available empty domain as a valid empty result. Direct mode makes one lookup
without calling a recursive engine. Distinct edges can have multiple assertions.
Reachability implies neither inherited contracts nor a proof of subsumption.

## Mutation evidence

The [driver](../project/reachability_pilot.py) installs disposable
RealizationRecord extension operators. For each engine, two directions and
two depths run as four separate single-partition operators. A full scan of
current payloads constructs live endpoint pairs and iterates set expansion
independently of the maintained indexes. The driver checks stored type and
member IDs and blocked state after each transaction, compares fresh reader key
sets between engines, and checks exact evaluation counts against hand-written
expectations. The oracle shares native current payloads with the kernel.
It cannot detect an error in those payloads.

All 20 committed steps per format passed on JSON, compact and interned.
A validation veto rolled back a first member and a new path. After reopen,
a member behind that rejected path woke zero selectors. The first member
of the reachable empty type woke both incoming selectors. A nested edge woke
only the incoming transitive selector. A duplicate assertion and removal of one
of two supports each woke zero. The final support removal in a cycle woke
three. The sequence also covered a diamond, retirement and restoration,
a non-type endpoint and blocked inputs. This measures invalidation at selector
granularity. An invalidated selector recomputes its entire reachable set.

## Paired timings

Median microseconds for a single incoming transitive selection on a warm
in-memory JSON record. Ratios are medians of within-pair elapsed times divided
by worklist time, with inclusive 25th–75th percentiles. Lower is faster.

| Shape and reachable types | Python | SQLite | Clingo | SQLite / Python | Clingo / Python |
|---|---:|---:|---:|---:|---:|
| chain 2 | 83 | 249 | 522 | 2.79 (2.23–3.39) | 6.01 (4.85–6.77) |
| star 2 | 82 | 210 | 453 | 2.66 (2.44–2.89) | 5.53 (4.99–6.07) |
| chain 32 | 844 | 1127 | 1758 | 1.29 (1.20–1.40) | 2.01 (1.81–2.31) |
| star 32 | 811 | 1058 | 1759 | 1.29 (1.15–1.43) | 2.08 (1.87–2.22) |
| chain 256 | 7223 | 7882 | 11307 | 1.06 (1.01–1.15) | 1.59 (1.42–1.64) |
| star 256 | 7028 | 7789 | 10762 | 1.12 (1.00–1.19) | 1.55 (1.38–1.77) |

The two-type star matches the current subtype count. The larger cases
probe branching and depth, with one member per reachable type. Each case
used 24 paired samples on one worker, four blocks of all six engine orders
interleaved across cases. Each engine ran once per case before timing.
All recorded 9, 99 and 771 distinct keys at sizes 2, 32 and 256 respectively.
Timing includes engine setup per call, tracked lookups, membership expansion
and sorting. It excludes import, fixture construction, reader construction,
verification, dependency persistence and commit. All arms used the same
Store. SQLite used a fresh scratch connection and Clingo a fresh Control.
Pooling, direct relational execution over specialized indexes and persistent
solver state could change the comparison. The narrow gap for larger SQLite
cases and overlapping variability warrant caution. This single-machine sample
does not rank general database engines.

## Reproduce

Use base `9e5844eb8a9e53a1a70c0d2d6741bbbf3c951c03` plus the two pilot
modules identified by SHA-256 in the [raw JSONL](query-reachability-results.jsonl).
The data includes all mutation counts, the head-107 digest and member hash,
runtime versions, distinct key counts and individual timings in nanoseconds.
In an isolated Python environment with SQLite JSON support, from the checkout run

```sh
python -m pip install clingo==5.8.0
python -m project.reachability_pilot verify
python -m project.reachability_pilot snapshot
python -m project.reachability_pilot measure --sizes 2 32 256 --rounds 4
```

Clingo is needed only for this comparison. The historical replay stops at
transaction 107. Future work on #119 still needs a versioned selector and a
predicate that admits future subtypes, backward replay and capture checks,
and rejection of unbounded candidate domains in restricted documentation and
evidence scopes even when empty. Verify those before editing the live binding.
Revisit a declarative backend when a concrete query requires multiple recursive
rules or joins that the existing evaluator would otherwise have to implement.
