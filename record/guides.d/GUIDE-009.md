---
number: 9
title: Native record prototype
status: Current
slug: native-record
section: native
---

# GUIDE-009: Native record prototype

Phase 5 is the first authoring API that does not depend on Markdown, Luria,
or Clingo. It reuses the phase-1 incremental kernel and stores native
objects in a new SQLite database with its own computation plan.

## Example

    from luria_substrate import Record

    with Record("knowledge.db") as record:
        tx = record.transaction(actor="maintainer", reason="Introduce a claim")
        claim = tx.create("type", code="CLAIM")
        active = tx.create("term", code="Active")
        title = tx.create("field", code="title")
        supports = tx.create("predicate", code="supports")
        a = tx.create(code="CLAIM-001", type_id=claim, standing=active,
                      properties={title: "An initial claim"})
        b = tx.create(code="CLAIM-002", type_id=claim)
        assertion = tx.relate(b, supports, a)
        tx.commit()

        tx = record.transaction(actor="maintainer", reason="Revise the expression")
        tx.revise(a, properties={title: "A revised claim"})
        tx.commit()

        print(record.at(a, 1).data)
        print(record.get(a).data)
        print(record.history(a))
        print(record.commit_info(2))
        print(record.lookup("outgoing", (b, supports)))

Object IDs are canonical UUID strings; callers may supply them to create
objects with known identities in a batch. Public codes are separate and can
be renamed. They are unique across current heads, including withdrawn
objects; an old spelling released by rename can be reused. Persistent
references use UUIDs, never public code strings.

## Authoritative state and projections

The native record's base collections are identity (ID, fixed kernel kind),
revision (ID, per-object revision number, commit, immutable canonical JSON),
object_head (ID, current revision number) and event (commit, ID, operation,
before revision number or 0, after revision number). The kernel commit log
records the actor, reason and resolved base changes. All four base
collections and the commit log publish atomically with maintained results.

The fixed kernel kinds are entity, type, field, term, predicate and relation.
User-defined types/fields/terms/predicates are objects with the same identity
and revision machinery as entities. A type is not a physical table. The
first model supports one optional structural type and one optional standing
term per object. Properties map stable field IDs to nested JSON values;
strings are literal values, not inferred references. There are no
user-defined field contracts, enum membership rules or transition enforcement
yet. JSON null differs from an absent property. Property updates replace the
whole property mapping; revision updates replace only named envelope fields.

Relations have their own identity, properties, lifecycle and revisions.
Their endpoints can be any existing identity, including another relation.
Predicate identities must have kind predicate. Duplicate assertions may
support one projected triple. Withdraw one assertion and the triple
survives until the last support disappears.

Current query collections are derived via tracked access paths: current,
public_code, classification, standing, property, asserted_relation,
asserted_edge and successor. Classification, standing, property and
asserted_relation omit withdrawn owners. Code and successor projections
include withdrawn owners. Asserted edges are not a claim of admissibility:
there is deliberately no automatic cascade, or inferred invalidation, when
an endpoint or ontology object is withdrawn. Existing references retain
their identity; future governance operators decide what requires review.

## Transactions

One operation per object per transaction. Create, revise, withdraw,
supersede (one or more live same-kind successors) and restore are distinct
events. Supersession withdraws the old object and records successors without
reclassifying its users. Restore clears current successor links but retains
historical revisions. Standing is independent of this kernel lifecycle;
withdrawing does not rewrite the standing term held in the revision.

A transaction stages commands, resolves all references against the proposed
final state under a coherent read snapshot, then acquires the kernel's
expected-head write lease. A concurrent commit invalidates the plan. New
objects can reference other new objects in the same batch, and code swaps
are atomic. Structural checks require existing identities of the correct
kernel kind, well-formed JSON, unique codes and valid supersession targets.
Invalid mutations and policy vetoes do not publish any part of the batch.
A trusted read-only validation callback receives the complete candidate
record including the staged commit and may raise to reject it.

The public Record API does not expose arbitrary fact mutation. This is an
embedded Python API, not a privilege or tamper-resistance boundary: direct
SQLite access or the underlying Store can bypass these invariants. Actor
names are supplied by the caller, not authenticated. Use a trusted broker
before exposing mutations to an agent.

Historical object queries use the immutable revision index; they do not
replay the entire database. Historical derived collections are not retained.
Use `with record.snapshot() as head:` to pin a consistent multi-call read
snapshot across concurrent commits. Do not mutate on that connection inside
the snapshot. Linear history, no branching, no
garbage collection, no wall-clock/valid-time model, no migration from
Markdown projections yet. Native and compatibility databases are separate.

## Extending maintained computation

Record accepts optional collections, access paths and operators with the
same contracts as Store. Every additional collection must have a producer;
extensions cannot introduce arbitrary authoritative facts or replace native
collections. Declare them in dependency order after the built-in projections,
and supply the same versioned plan when reopening the database.

For example, a governance operator keyed by classification can read the
outgoing relation access path. Introducing an assertion invalidates the
affected partition. Editing an unrelated property changes an object revision
but not the edge or classification collection, so that operator is not
reevaluated. Operator code remains trusted, deterministic Python and must
use Reader for all inputs. Changing the plan requires rebuilding into a
new database; live plan migration is not implemented.

## Next

Extend native objects with text fragments, revision-pinned selections,
attribution, ordered placements, and searchable realization source maps.
The later ontology phase will add explicit n:m conceptual transformations
and migration obligations. Supersession is only an initial lifecycle
operation; it does not model specialization, factorization or recomposition
on its own. Native operators presently maintain structural projections,
not Luria's full lint semantics.
