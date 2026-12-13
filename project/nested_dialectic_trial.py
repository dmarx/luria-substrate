"""REQ-034 pilot: direct-objection slice of pinned Nucleation dialectic.

The native binding owns edge selection. A trusted realization adapter
expands each claim once, preserving later references and rootless cycles.
No new query language or claim of full dialectic parity.
"""
from luria_substrate import BlockedView
from luria_substrate.structured_selection import capture_selection, digest
from luria_substrate.native import canonical


def capture_thread(record, binding, *, max_occurrences=10000):
    if type(max_occurrences) is not int or not 1 <= max_occurrences <= 100000:
        raise ValueError("explicit bounded occurrence budget required")
    with record.snapshot() as head:
        flat = capture_selection(record,binding,{"parent":None,"reply":None})
        selected = flat["selection"]
        cols = selected["result"]["columns"]
        if [c["name"] for c in cols] != ["parent","reply"]:
            raise BlockedView("expected parent/reply row interface")
        entries = {tuple(e["path"]):e for e in selected["occurrences"]}
        adjacency, material, replies = {}, {}, set()
        for i,row in enumerate(selected["result"]["rows"]):
            a,b = (cell["id"] for cell in row)
            adjacency.setdefault(a,[]).append((b,i))
            replies.add(b)
            for ident,column in ((a,"parent"),(b,"reply")):
                entry=entries[i,column]
                prior=material.setdefault(ident,entry)
                if prior["identity"] != entry["identity"]:
                    raise BlockedView("inconsistent identity revision")
        # Explicit pilot order by native identity, not legacy template order.
        # Retain all rows and exact row references even for repeated visits.
        seen, nodes = {}, []
        def expand(root):
            pending=[(root,None,None)]
            while pending:
                ident,parent,edge=pending.pop()
                if len(nodes)>=max_occurrences:
                    raise BlockedView("nested occurrence budget exceeded")
                index=len(nodes)
                if ident in seen:
                    nodes.append({"identity":material[ident]["identity"],
                                  "parent":parent,"edge_row":edge,
                                  "reference_to":seen[ident],"passage":None})
                    continue
                seen[ident]=index
                nodes.append({"identity":material[ident]["identity"],
                              "parent":parent,"edge_row":edge,
                              "reference_to":None,"passage":material[ident]["path"]})
                pending.extend((child,index,row) for child,row in reversed(adjacency.get(ident,[])))
        for root in sorted(adjacency.keys()-replies):
            expand(root)
        for root in sorted(adjacency):
            if root not in seen:
                expand(root)
        semantic={"flat":selected,"nodes":nodes,"max_occurrences":max_occurrences,
                  "order":"native-identity-v1","policy":"expand-once-reference-v1"}
        return {"format":"nested-dialectic-trial-v1","base_commit":head,
                "selection":semantic,"selection_digest":digest(semantic)}


def render_thread(captured, *, heading="Direct objections"):
    """Pure presentation of already selected occurrences; no graph traversal."""
    s=captured["selection"]
    entries={tuple(e["path"]):e for e in s["flat"]["occurrences"]}
    lines=[heading,""]
    depths=[]
    for i,node in enumerate(s["nodes"]):
        depth=0 if node["parent"] is None else depths[node["parent"]]+1
        depths.append(depth)
        if node["reference_to"] is not None:
            label=f"Reference to occurrence {node['reference_to']+1}"
        else:
            label=entries[tuple(node["passage"])]["text"]
        lines.append("  "*depth+f"- [{i+1}] "+label.replace("\n","\n"+"  "*(depth+1)))
    return {"text":"\n".join(lines)+"\n","json":canonical(captured)+"\n"}
