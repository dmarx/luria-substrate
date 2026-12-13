"""Bounded project pilot: one-hop derived fields over authored properties.

No template evaluation, recursive derived values, automatic override,
or mutation of source fields. A rule is versioned in the fixed plan; this
is not a first-class native field definition yet.
"""
from dataclasses import asdict, dataclass
import json

from luria_substrate.kernel import AccessPath, Collection, Domain, Operator
from luria_substrate.native import _id, canonical
from luria_substrate.review_facts import current, ref


@dataclass(frozen=True)
class Rule:
    subject_type: str
    output: str
    source: str
    index: int | None = None
    follow: str | None = None
    follow_index: int | None = None
    target_type: str | None = None

    def __post_init__(self):
        for oid in (self.subject_type,self.output,self.source):
            _id(oid)
        for index in (self.index,self.follow_index):
            if index is not None and (type(index) is not int or index<0):
                raise ValueError("nonnegative position required")
        if self.follow is None:
            if self.follow_index is not None or self.target_type is not None or self.output==self.source:
                raise ValueError("invalid local derivation")
        else:
            _id(self.follow)
            _id(self.target_type)


def derivation_plan(rules):
    if (type(rules) is not tuple or not rules or not all(isinstance(r,Rule) for r in rules)
            or len({(r.subject_type,r.output) for r in rules})!=len(rules)):
        raise ValueError("distinct derivation per type/output required")
    specs={(r.subject_type,r.output):r for r in rules}
    version=canonical(["derived-field-v1",[asdict(r) for r in rules]])
    collections,paths,operators=[],[],[]

    def add(name,arity,reads,fn,domain=None,**indexes):
        collections.append(Collection(name,arity))
        paths.extend(AccessPath(p,name,cols) for p,cols in indexes.items())
        operators.append(Operator(name,name,reads,fn,domain,version))

    def rule_domain(key,reader):
        return set(specs)

    add("df_rule",2,(),rule_domain,df_rules=())
    rule_keys=Domain("df_rules",(),(0,1))

    def subjects(key,reader):
        typ,field=key
        return {(typ,field,oid) for _,oid in reader.lookup("type_members",(typ,))}

    add("df_subject",3,("type_members",),subjects,rule_keys,df_subjects=())

    def schema(key,reader):
        rule=specs[key]
        pins={}
        definitions={}
        inputs=[(rule.subject_type,"type"),(rule.output,"field"),(rule.source,"field")]
        if rule.follow is not None:
            inputs.extend(((rule.follow,"field"),(rule.target_type,"type")))
        missing=[]
        for oid,kind in inputs:
            if (oid,kind) not in reader.lookup("ontology_live_of",(oid,)):
                missing.append(oid)
                continue
            obj=current(reader,oid)
            pins[oid]=ref(obj)
            definitions[oid]=obj["data"]["ontology"]
        if missing:
            state={"status":"blocked","reason":"unavailable schema input","inputs":sorted(set(missing))}
        else:
            out,source=definitions[rule.output],definitions[rule.source]
            compatible=(out["value_type"] in ("string","term","json")
                        and out["value_type"]==source["value_type"]
                        and out["many"]==(source["many"] and rule.index is None)
                        and (rule.index is None or source["many"]))
            if rule.follow is not None:
                follow=definitions[rule.follow]
                compatible=compatible and follow["value_type"]=="reference" and follow["many"]==(rule.follow_index is not None)
            state={"status":"ok" if compatible else "blocked",
                   "reason":None if compatible else "incompatible field definition",
                   "output":out}
        return {(key[0],key[1],canonical({**state,"schema_pins":pins}))}

    add("df_schema",3,("current_of","ontology_live_of"),schema,rule_keys,df_schema_of=(0,1))

    def values(key,reader):
        typ,field,subject=key
        rule=specs[(typ,field)]
        _,_,raw=next(iter(reader.lookup("df_schema_of",(typ,field))))
        schema=json.loads(raw)
        obj=current(reader,subject)
        properties=obj["data"]["properties"]
        result={"rule":asdict(rule),"schema_pins":schema["schema_pins"],
                "subject":ref(obj),"source":None,"reads":[],
                "authored_output":{"present":field in properties},
                "status":"blocked"}
        if field in properties:
            result["authored_output"]["value"]=properties[field]
        def finish(status,reason=None,**extra):
            return {(subject,field,canonical({**result,"status":status,"reason":reason,**extra}))}
        if schema["status"]!="ok":
            return finish("blocked",schema["reason"])
        def raw_field(value,field,index):
            props=value["data"]["properties"]
            present=field in props
            raw=props.get(field)
            read={"object":ref(value),"field":field,"present":present,"index":index}
            if present:
                read["authored_value"]=raw
            result["reads"].append(read)
            if not present:
                return "missing",None
            if index is None:
                return "ok",raw
            if type(raw) is not list:
                return "inadmissible",None
            return ("ok",raw[index]) if index<len(raw) else ("missing",None)
        source=obj
        if rule.follow is not None:
            state,target=raw_field(obj,rule.follow,rule.follow_index)
            if state!="ok":
                return finish(state,"reference selection")
            if type(target) is not str:
                return finish("inadmissible","reference is not a single identity")
            try:
                _id(target)
            except (ValueError,InvalidMutation):
                return finish("inadmissible","invalid reference identity")
            source=current(reader,target)
            if source is None or source["data"]["withdrawn"]:
                return finish("blocked","unavailable referenced identity",target=target)
            result["source"]=ref(source)
            if source["data"]["type_id"]!=rule.target_type:
                return finish("inadmissible","wrong referenced type")
        result["source"]=ref(source)
        state,value=raw_field(source,rule.source,rule.index)
        if state!="ok":
            return finish(state,"source value selection")
        spec=schema["output"]
        if spec["many"] and type(value) is not list:
            return finish("inadmissible","expected ordered list",candidate=value)
        candidates=value if spec["many"] else [value]
        kind=spec["value_type"]
        eligible=True
        if spec["vocabulary"] is not None:
            vocab=spec["vocabulary"]
            if (vocab,"vocabulary") not in reader.lookup("ontology_live_of",(vocab,)):
                return finish("blocked","unavailable output vocabulary",candidate=value)
            vocabulary=current(reader,vocab)
            result["schema_pins"][vocab]=ref(vocabulary)
            members={oid for _,oid in reader.lookup("vocabulary_members",(vocab,))}
        else:
            members=None
        for item in candidates:
            if kind in ("string","term") and type(item) is not str:
                eligible=False
            elif kind=="term":
                live=(item,"term") in reader.lookup("ontology_live_of",(item,))
                if not live or (members is not None and item not in members):
                    eligible=False
                elif live:
                    result["schema_pins"][item]=ref(current(reader,item))
        if not eligible:
            return finish("inadmissible","output contract",candidate=value)
        return finish("derived",value=value)

    add("df_value",3,("df_schema_of","current_of","ontology_live_of","vocabulary_members"),
        values,Domain("df_subjects",(),(0,1,2)),df_value_of=(0,1))
    return dict(collections=collections,paths=paths,operators=operators)


def derived_value(record,subject,field):
    rows=record.lookup("df_value_of",(subject,field))
    if not rows:
        return None
    _,_,raw=next(iter(rows))
    return json.loads(raw)
