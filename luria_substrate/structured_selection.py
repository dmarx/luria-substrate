"""Bounded structured selection and attributed publication (#133).

A live native row binding selects; a trusted bounded adapter realizes
selected material columns at the exact row revisions. An immutable native
fragment stores the captured JSON envelope, not an asserted truth claim
or a new first-class structured capture kind. Renderers never query.
"""
from dataclasses import asdict
from hashlib import sha256
import json

from luria_substrate import BlockedView, InvalidMutation, Selection
from luria_substrate.kernel import StaleHead
from luria_substrate.native import canonical, _id

FORMAT = "structured-selection-pilot-v1"


def digest(value):
    return sha256(canonical(value).encode("ascii")).hexdigest()


def validate_passages(passages):
    """Validate authored passage column/range syntax, not availability."""
    if type(passages) is not dict or not passages:
        raise InvalidMutation("explicit passage columns required")
    for name, interval in passages.items():
        if type(name) is not str or not name.isidentifier():
            raise InvalidMutation("invalid passage column")
        if interval is not None and (type(interval) is not list or len(interval)!=2
                or any(type(i) is not int for i in interval)
                or not 0<=interval[0]<interval[1]):
            raise InvalidMutation("invalid passage interval")
def capture_selection(record, binding, passages):
    """Read one coherent selection; passages map identity column to range.

    None selects the whole material; [start,end] selects a nonempty
    Unicode range. No per-row policy, filtering, or deduplication in
    rendering. Repeated appearances remain separately addressed.
    """
    _id(binding)
    validate_passages(passages)
    with record.snapshot() as head:
        result = record.query_result(binding)
        if result.get("result_kind")!="rows":
            raise BlockedView("structured selection requires row result")
        columns=result["columns"]
        names={c["name"]:i for i,c in enumerate(columns)}
        if any(name not in names or columns[names[name]]["kind"]!="identity"
               for name in passages):
            raise BlockedView("incompatible passage column")
        # A declared identity type does not imply every member is text
        # material. On an empty selection no material is needed; on any
        # nonmaterial member block rather than skip it.
        entries=[]
        for row_index,row in enumerate(result["rows"]):
            for name in sorted(passages,key=names.__getitem__):
                cell=row[names[name]]
                try:
                    material=record.realize(cell["id"],cell["revision"])
                except InvalidMutation as exc:
                    raise BlockedView("selected passage is not text material: "+cell["id"]) from exc
                start,end=passages[name] or [0,len(material.text)]
                if end>len(material.text):
                    raise BlockedView("selected passage interval exceeds material")
                sources=[]
                if start!=end:
                    selection=Selection(cell["id"],cell["revision"],((start,end),))
                    for span in material.origins(selection):
                        fragment=record.revision(span.fragment,1)
                        sources.append({**asdict(span),"fragment_revision":1,
                            "authors":fragment.data["text"]["authors"],
                            "source":fragment.data["text"]["source"]})
                entries.append({"path":[row_index,name],"identity":cell,
                    "interval":[start,end],"text":material.text[start:end],"sources":sources})
        # Retain the exact full upstream answers, not just digests.
        # Native v9 inputs pin each direct answer, recursively. Repeated
        # inputs share an entry here; row and passage occurrences do not.
        upstream={}
        todo=[result]
        while todo:
            answer=todo.pop()
            for pin in answer.get("inputs",{}).values():
                oid=pin["binding"]
                if oid not in upstream:
                    upstream[oid]=record.query_result(oid)
                    todo.append(upstream[oid])
                if digest(upstream[oid])!=pin["result_digest"]:
                    raise BlockedView("upstream result changed during selection")
        semantic={"binding":binding,"passages":passages,"result":result,
                  "upstream":upstream,"occurrences":entries}
        return {"format":FORMAT,"base_commit":head,"selection":semantic,
                "selection_digest":digest(semantic)}


def stage_capture(transaction, binding, passages, *, code=None):
    """Explicitly stage a fragment capture of the committed transaction base."""
    record=transaction.record
    with record.snapshot() as head:
        if head!=transaction.expected_head:
            raise StaleHead("structured capture must pin transaction base")
        value=capture_selection(record,binding,passages)
        return transaction.fragment(canonical(value),code=code)


def read_capture(record, oid):
    rev=record.revision(oid,1)
    if rev.kind!="fragment":
        raise InvalidMutation("expected structured capture fragment")
    try:
        value=json.loads(rev.data["text"]["content"])
        if value["format"]!=FORMAT or digest(value["selection"])!=value["selection_digest"]:
            raise ValueError("digest mismatch")
        if type(value["base_commit"]) is not int or value["base_commit"]>=rev.commit:
            raise ValueError("capture base must precede fragment commit")
    except (ValueError, KeyError, TypeError) as exc:
        raise InvalidMutation("invalid structured capture envelope") from exc
    return value


def freshness(record, captured):
    selection=captured["selection"]
    try:
        live=capture_selection(record,selection["binding"],selection["passages"])
    except (BlockedView,InvalidMutation):
        return "blocked"
    return "fresh" if live["selection_digest"]==captured["selection_digest"] else "stale"


def render(captured, *, heading="Selected passages"):
    """Human and machine outputs from exactly the same captured data.

    Plain text headings are trusted presentation inputs. Each passage
    retains its occurrence path and exact output offsets. Attributed
    source slices can be independently checked against immutable fragments.
    """
    selection=captured["selection"]
    text=heading+"\n\n"
    output=[]
    for entry in selection["occurrences"]:
        label=f"Row {entry['path'][0]+1} / {entry['path'][1]}\n"
        text+=label
        start=len(text)
        text+=entry["text"]
        output.append({"path":entry["path"],"start":start,"end":len(text)})
        text+="\n\n"
    machine=canonical(captured)+"\n"
    return {"text":text,"json":machine,"manifest":{
        "selection_digest":captured["selection_digest"],"renderer":"plain-passages-v1",
        "heading":heading,"occurrences":output,
        "outputs":{"text":sha256(text.encode("utf-8")).hexdigest(),
                   "json":sha256(machine.encode("utf-8")).hexdigest()}}}
