"""One-time native project ontology migration; no library extension."""
import json
import sys
from pathlib import Path
from luria_substrate import Placement, Selection
from luria_substrate.journal import Journal
from luria_substrate.project_record import check, resolve

root = Path(sys.argv[1])
with Journal(root, validate=check) as j:
    r = j.record
    assert r.head == 84
    t = r.transaction(actor="ChatGPT", reason="Owner-endorsed vocabulary reuse and single CONCEPT scheme; consolidate pilot predicates without rewriting history")
    def oid(code):
        return resolve(r, code)
    desc = oid("description")
    def definition(code, **updates):
        v = r.get(oid(code))
        t.revise_definition(v.id, {**v.data["ontology"], **updates})
    def body(code, title, text, typ, **kw):
        material = "\n## " + title + "\n\n" + text + "\n"
        f = t.fragment(material, authors=["ChatGPT"])
        return t.composition([Placement.slice(f, 0, len(material))], code=code, type_id=typ, **kw)
    source = t.create(code="SRC-VOCABULARY-REUSE", type_id=oid("SOURCE"), properties={
        oid("source-locator"): "https://github.com/dmarx/Nucleation/blob/main/luria.yaml",
        oid("source-title"): "Nucleation shared field and relation registries; precedent for owner-endorsed vocabulary reuse"})
    # Reuse origin, retaining the original assertion identity and history.
    origin = oid("origin")
    origin_spec = r.get(origin).data["ontology"]
    definition("origin", source_types=sorted(set(origin_spec["source_types"] + [oid("COMMITMENT"), oid("CONCEPT"), oid("GOAL"), oid("REQUIREMENT")])))
    # These are provenance, not evidence or claims of satisfaction.
    for code in ("CONCEPT-ADDRESSABILITY", "CONCEPT-INDEPENDENT-ADDRESSABILITY"):
        t.relate(oid(code), origin, oid("SRC-ADDRESSABILITY-DISCUSSION"))
    for code in ("CONCEPT-RUNTIME-INDEPENDENCE", "GOAL-002", "REQ-002"):
        t.relate(oid(code), origin, oid("SRC-RUNTIME-INDEPENDENCE"))
    # The required premise is genuinely a dependency, not merely aboutness.
    dep = oid("depends-on")
    dep_spec = r.get(dep).data["ontology"]
    definition("depends-on", target_types=sorted(set(dep_spec["target_types"] + [oid("REQUIREMENT")])))
    # Revise the existing assertions, rather than allocate duplicate identities.
    retired = {oid(c): c for c in ("commitment-origin", "grounded-in-requirement", "concept-reference", "commitment-reference")}
    for rel, kind in r.facts("identity"):
        if kind != "relation":
            continue
        v = r.get(rel)
        if v.data["withdrawn"]:
            continue
        a, p, b = v.data["relation"]
        if p == oid("commitment-origin"):
            t.revise(rel, relation=[a, origin, b])
        elif p == oid("grounded-in-requirement"):
            t.revise(rel, relation=[a, dep, b])
        elif p in retired:
            # Weak references are not silently upgraded to semantic reliance.
            t.withdraw(rel)
    for pred, code in retired.items():
        t.withdraw(pred)
    # Native fusion events pin both input definitions and the revised
    # surviving definition. Predicate assignments currently need an explicit
    # migration audit: kernel obligations cover type and term assignments.
    for old_code, new_code, explanation in (
        ("commitment-origin", "origin", "Same attributed provenance semantics; widen the shared origin contract."),
        ("grounded-in-requirement", "depends-on", "GL-017 explicitly relies on REQ-002 as a governing premise; preserve that reliance while widening the shared dependency contract."),
    ):
        a, b = r.get(oid(old_code)), r.get(oid(new_code))
        fragment = t.fragment(explanation, authors=["ChatGPT"])
        t.transform("fusion", [(a.id, a.number), (b.id, b.number)],
                    [(b.id, b.number+1)], rationale=Selection(fragment, 1, ((0,len(explanation)),)))
    # Labels are a reusable descriptive field; not a second TERM type.
    label = r.resolve("preferred-term")
    if label is None:
        label = t.define_field("string", code="preferred-term", properties={desc:"Standardized linguistic expression chosen to denote a concept; not its identity."})
    concept = oid("CONCEPT")
    old = r.get(concept)
    spec = old.data["ontology"]
    t.revise_definition(concept, {**spec, "fields":sorted(set(spec["fields"]+[label])), "required":sorted(set(spec["required"]+[label]))},
                        properties={**old.data["properties"],desc:"Independently addressable conceptual knowledge with a required preferred term and authored definition."})
    for _, c in r.lookup("type_members", (concept,)):
        v = r.get(c)
        name = r.realize(c).text.lstrip().splitlines()[0].removeprefix("## ")
        t.revise(c, properties={**v.data["properties"],label:name})
    terms = [
        ("IDENTITY","Identity","What distinguishes a subject as the same or different subject across references and revisions."),
        ("ADDRESS","Address","Reference value interpreted in a resolution context to locate a referent. It need not encode ordering or physical location."),
        ("INDEX","Index","A positional index locates within an ordered collection; a lookup index facilitates retrieval. Neither is necessary for an address."),
        ("RESOLUTION","Resolution","Interpreting a reference in its declared context to determine its referent, or report that resolution fails or is ambiguous."),
        ("SCHEME","Ontology scheme","Coordinated set of structural types, fields, predicates and constraints serving a modeling purpose; not itself a kernel kind."),
        ("STRUCTURAL-TYPE","Structural type","Native ontology definition governing the permitted structure of entities in a category."),
        ("FIELD","Field","Reusable native definition of a property and its value contract."),
        ("PREDICATE","Predicate","Reusable native definition of the meaning and admissible endpoints of a relationship."),
        ("CONCEPT","Concept","An independently addressable idea, denoted by a chosen preferred term; not necessarily an executable structural definition."),
        ("LIBRARY","Substrate library","Domain-independent representation, querying, maintenance and validation mechanisms."),
        ("PROJECT-ONTOLOGY","Project ontology","Native structural definitions a particular consumer uses to organize its record."),
        ("PROJECT-POLICY","Project policy","Consumer-specific norms, commitments and acceptance conditions."),
        ("PROJECT-ADAPTER","Project adapter","Consumer-specific executable behavior not yet expressible through the library's native mechanisms."),
        ("PROJECT-RECORD","Project record","Particular body of knowledge maintained by a consumer using the substrate."),
    ]
    for suffix, term, text in terms:
        c = body("CONCEPT-"+suffix, term, text, concept, properties={label:term})
        t.relate(c, origin, source)
    gl = body("GL-018","Prefer ontology vocabulary reuse",
              "Before defining a field or predicate, inspect the native dictionary and reuse a definition with the intended semantics. Generalize admissible scope when justified; introduce a distinct definition only for a consequential semantic distinction. Prefer native project ontology to project-specific library code when existing mechanisms suffice. Retired pilot references remain historically readable; do not interpret generic aboutness as dependency, provenance or evidence.",
              oid("GUIDELINE"), standing=oid("Active"), properties={oid("style-guide"):True})
    t.relate(gl, origin, source)
    t.relate(gl, dep, oid("GL-011"))
    t.relate(gl, dep, oid("GL-017"))
    evidence = t.create(code="SRC-PREDICATE-MIGRATION-COVERAGE", type_id=oid("SOURCE"), properties={
        oid("source-locator"): "https://github.com/dmarx/luria-substrate/blob/58a4a18aa5ece481933e830a6321ef9f263eaaca/luria_substrate/ontology.py",
        oid("source-title"): "Source inspection: _migration_sources and _assignment_rows"})
    obs = body("OBS-040","Predicate transformations do not generate assignment migration obligations",
        "The vocabulary consolidation exposed a coverage boundary: native fusion events accept predicate participants and pin their revisions, but _migration_sources filters participants to types and terms, and _assignment_rows collects type, standing and term-valued field assignments rather than relation predicate usage. Consequently zero outstanding migration obligations does not establish that predicate migration is complete. This is a source-inspection observation; independent counterexample testing is still needed. The current two fusions explicitly migrate live relation assertions and retire the old predicates. The human lineage projection discloses the coverage boundary.",
        oid("OBSERVATION"), standing=oid("Active"))
    t.relate(obs, oid("evidence"), evidence)
    j.append(t)
    assert not r.findings()
    assert not r.obligations()
    print("NATIVE_VOCABULARY_85="+json.dumps((root/"000085.json").read_text()))
