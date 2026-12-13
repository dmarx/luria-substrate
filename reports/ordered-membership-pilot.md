# Ordered membership and vocabulary pilot (#129/#130)

Motivated by REQ-032 and REQ-030, Nucleation's reading line attribution,
works groups, and the derived primary_topic discovery (#140 / proposed
REQ-037). This opt-in project experiment runs independently of the
unmerged v7 anti-join PR #143; no saved syntax or journal changes.

A many-valued term field is an ordered authored list, whereas native
vocabulary members are a set. Keep the following separate:
- raw field state and ordered occurrences, including duplicates,
  explicit null/invalid shape, missing and empty;
- eligible occurrence: exact declared live vocabulary term;
- distinct any-membership versus primary membership (position zero,
  never the first *eligible* value);
- group domain driven by the live declared vocabulary, including zero
  eligible members;
- counts by any membership and primary membership.

This is one explicit eligibility policy for the experiment, not an
automatic rewrite of authored values, contract enforcement, general
default or derived-field language. Wrong-shaped and unresolved values
remain inspectable as raw material; changing the vocabulary can change
their eligibility without changing the material. Missing/incompatible
schema blocks the plan. Native vocabulary sets have no authored
presentation order; if a consumer needs ordered groups it must specify
an independent order. That distinction is important for #131.

Tests compare all six maintained collections with an independent current
revision scan across json/compact/interned. Mutations include reorder,
duplicate removal, ineligible first position, empty/missing/null,
unresolved term resolution, first member, ontology change, rollback,
reopen and schema withdrawal/restore. Removing a redundant duplicate
must not trigger group counts when projected membership is unchanged.
The pilot makes no runtime speed claim or complete native query
satisfaction claim; Actions verification pending.

Follow-on: use the measured stage boundaries to specify a versioned
native multivalue selector and structured count rows. Keep authored
property extraction distinct from versioned derivations (#140); do not
infer effective values from a missing authored field.
