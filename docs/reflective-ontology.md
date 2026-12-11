# Reflective ontology

Phase 7 adds OntologyRecord, an opt-in native text plan. Definitions,
conceptual transformations and review decisions are native objects.
They share the identity, immutable revision and atomic transaction model.
Existing Record/TextRecord databases keep their plans; use [explicit copy
migration](plan-migration.md) to upgrade.

## Define and evolve contracts

    from luria_substrate import OntologyRecord

    with OntologyRecord("knowledge.db") as record:
        tx = record.transaction(actor="researcher", reason="Introduce claim schema")
        active = tx.create("term", code="Active")
        proposed = tx.create("term", code="Proposed")
        standing = tx.vocabulary([active, proposed])
        title = tx.define_field("string", code="title")
        claim = tx.define_type(code="CLAIM", fields=[title], required=[title],
                               closed=True, standing_vocabulary=standing,
                               require_standing=True, transitions=[(proposed, active)])
        a = tx.create(type_id=claim, standing=proposed, properties={title: "A claim"})
        tx.commit(strict=True)

        tx = record.transaction(actor="researcher", reason="Promote")
        tx.revise(a, standing=active)
        tx.commit(strict=True)

Definitions are revisioned data, not physical schema. revise_definition
replaces a complete definition; get(id).data["ontology"] returns a copy
that can be edited and passed back. A plain native type/field/predicate
without a definition remains permissive. The definition shapes are:

- type: fields, required, closed, standing_vocabulary, require_standing,
  transitions (null for unrestricted, otherwise a list of [before, after]
  term IDs; null is also allowed as one endpoint).
- field: value_type, many, vocabulary, target_kind. Supported types: json,
  string, integer, number, boolean, reference, term. "many" requires a JSON
  list; no min/max cardinality or uniqueness beyond that. For references and
  terms, strings represent stable IDs; reference can restrict kernel kind,
  term can restrict vocabulary. No automatic string-to-ID coercion.
- vocabulary: members (distinct term IDs).
- predicate: source_types and target_types (null unrestricted, otherwise
  lists of exact structural type IDs; no subtype inference).

Structural errors (malformed definitions, missing ontology IDs, wrong kinds)
reject a transaction. Contract violations on live instances are maintained
findings, not destructive mutations. Missing required values, wrong value
types, unknown referenced values, vocabulary mismatches, retired concepts,
and inadmissible relation endpoints are examples. The authored relation
graph is not filtered by these findings. Ordinary JSON values are not
inferred to be references. Strict commit rejects any current contract
findings in the candidate (including old ones); default permits unresolved
knowledge and retains findings. Standing transition rules reject disallowed
standing changes on an existing live object under the candidate type's
contract; they are event constraints, not retroactive lint findings.
Creation, withdrawal and restoration are not standing transitions. Contract
definitions remain readable after withdrawal; retirement is separate from
meaning. Definition references are validated for existence and kind, not
complete self-governance of retired definitions.

## Conceptual transformations

    tx = record.transaction(actor="researcher", reason="Separate kinds of claim")
    descriptive = tx.define_type(code="DESCRIPTIVE")
    normative = tx.define_type(code="NORMATIVE")
    transformation = tx.transform(
        "partition", [(claim, 1)], [(descriptive, 1), (normative, 1)],
        exhaustive=True, disjoint=True,
    )
    tx.supersede(claim, [descriptive, normative])  # separate, explicit operation
    tx.commit()

A transformation is an immutable event with revision-pinned inputs (must
exist before transaction), outputs (can be introduced in the transaction),
optional pinned textual rationale Selection, and declared exhaustive/disjoint
flags. The flags are assertions, not inferred guarantees. Kinds: partition
(1 to >=2), specialization (1 to >=1), fusion (>=2 to 1), factorization
(>=1 to >=2), recomposition (>=1 to >=1). Participants are distinct ontology
identities within each side and may share identity across sides only if
the revision differs. An event by itself neither retires its inputs nor
creates subtype relationships nor automatically reclassifies anything.
record.lineage(concept) returns immediate participant rows; historical
lineage is not synchronic subsumption.

## Migration obligations

Review is enabled by default except for specialization; override with
review=True/False. A review-enabled event indexes its source type and term
identities. Live assignments of those identities (structural type, standing,
or values of term-typed fields) produce review obligations. Candidate outputs
are same-kind output revision pairs other than the original identity. No
candidate is an accepted classification. The obligations may have zero
candidates, or several. Fields, predicates and vocabularies participate in
lineage, but do not yet generate dedicated migration obligations themselves.

    for obligation in record.obligations(transformation=transformation):
        print(obligation.subject, obligation.axis, obligation.candidates)

Explicitly changing the assignment removes the corresponding obligation;
this does not prove that the replacement is correct. A maintainer can also
review an outstanding obligation without changing the assignment:

    obligation = record.obligations(subject=a)[0]
    tx = record.transaction(actor="researcher", reason="Review historical assignment")
    decision = tx.review_migration(obligation, disposition="retain",
                                    rationale="Keep original classification for this revision.")
    tx.commit()

"retain" and "not-applicable" are attributable immutable decisions pinned
to the subject's exact revision. Decisions must refer to a current
obligation and an unchanged subject; they can be withdrawn/restored.
A later subject revision conservatively reopens review. Review is separate
from contract findings; retaining a retired classification does not make
it admissible. This phase treats current assignment presence as the
trigger, even if assigned after the transformation. It does not persist
individual historical obligation lifecycles or infer semantically equivalent
assignments. A field changed away from term type stops producing term
assignment rows; historic property/definition revisions remain available.

## Incremental computation

Definitions and live-presence projections isolate semantics from revision
numbers and public labels. Contract findings read indexed membership,
field values, definitions and endpoint classifications; absent reference
values and empty vocabulary lookups are tracked. Migration obligations are
partitioned by subject and depend on assignments, source transformations
and applicable decisions. Definition edits and concept transformations
propagate through the same transactional scheduler as text and graph state.
All current derived state, FTS5 updates and semantic events roll back
together if candidate validation fails. Strict policy does not reject
outstanding migration obligations unless a caller supplies such a policy.

No inheritance, multiple structural types, compiled user rule language,
automatic migration or complete Luria lint equivalence is asserted.
No new runtime dependencies beyond the SQLite FTS5-enabled text plan.
No Nucleation-scale native ontology benchmark has been performed.

## Authored descriptions and reflection

Ontology concepts are native objects and can carry ordinary revisioned
properties alongside their structural definitions. For example:

    tx = record.transaction(actor="editor", reason="Describe a new concept")
    description = tx.define_field("string", code="description")
    claim = tx.define_type(code="CLAIM", properties={description: "An assertion under inquiry."})
    tx.commit()

Reuse an existing description field where one is already defined. This is
informative prose, not a new structural constraint or a default materialized
on every object. The native ontology publication scope selects concept
kinds, a description field identity and lifecycle inclusion explicitly.
See [the data dictionary configuration](publication-configuration.md#reflective-ontology-publications)
and [system architecture](architecture.md#2-logical-knowledge-attributed-text-and-justification).
