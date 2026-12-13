# Is metamodel classification necessary for conceptual subsumption?

Owner permits an exploratory pilot, not adoption. The existing COMMITMENT
hierarchy is deliberately untouched. The comparison uses a disposable
record with a synthetic three-level hierarchy. See transaction 106 and
docs/requirements.md for the adopted distinction between conceptual
subsumption and executable inheritance.

## Predictions and discriminating tests

1. A narrower category denotes a subset of a broader category. A type
   definition as an object can itself be classified, independently of
   what its instances denote. The ordinary commitment population remains
   constant when a definition receives a metaclass.
2. A metaclass can govern properties on type-definition objects and
   constrain predicate endpoints by exact structural classification.
   Missing criteria-policy metadata should yield a finding without
   changing the conceptual hierarchy or its selected commitments.
3. A negative control attempts to classify an ordinary entity as a
   metaclass member. Current native validation is expected to accept it:
   metaclass classification is not a kind restriction. This bounds the
   claim of added enforcement.
4. An independently authored role relation can represent the intended
   set too. No claim of unique representational expressivity: the
   difference is use of the existing structural contract machinery
   versus an authored relation and separate validation policy.

No new kernel kind, no modification of authoritative journal, no claim
that COMMITMENT itself should be a metatype. The pilot does not compare
performance or maintenance cost, and does not prove real project demand
for metaclasses. If conceptual subsumption is the only present need,
existing relationships suffice. Any decision to classify live ontology
objects requires separate review.

Run python -m project.metamodel_pilot. The workflow emits evidence for
each prediction; this report does not assert outcomes before execution.
