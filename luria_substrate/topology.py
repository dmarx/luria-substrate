"""Read-only reflective topology, separate contracts from assertions.

Relationship endpoints use a definition identity, structural instance group,
or explicit unclassified kernel-kind bucket. Structural memberships remain
exact even when a classified definition is independently rendered. Conceptual subtype assertions are not inheritance.
No Cartesian expansion of unrestricted predicate endpoints.
"""
from collections import defaultdict

def topology(record):
    with record.snapshot() as head:
        revisions={oid:record.revision(oid) for oid,_ in record.facts("identity")}
        def label(v): return v.data["code"] or v.id
        def pin(v):
            return {"id":v.id,"revision":v.number,"commit":v.commit,"code":label(v),
                    "kind":v.kind,"withdrawn":v.data["withdrawn"],
                    "type_id":v.data["type_id"]}
        def group(v):
            # A definition used as a relationship endpoint is the definition
            # itself, not an instance of its own structural type. Keep its
            # identity distinct from the aggregate of instances.
            return "definition:"+v.id if v.kind=="type" else v.data["type_id"] or "kind:"+v.kind
        nodes={v.id:{**pin(v),"members":0} for v in revisions.values() if v.kind=="type"}
        for v in revisions.values():
            if v.kind=="type":
                key=group(v)
                nodes[key]={**pin(v),"id":key,"definition_id":v.id,"code":label(v)+" (definition)","members":0}
            key=group(v)
            if key not in nodes:
                nodes[key]={"id":key,"code":"Unclassified "+v.kind,"kind":v.kind,"withdrawn":False,"members":0}
            if not v.data["withdrawn"]:
                nodes[key]["members"]+=1
                if v.kind=="type" and v.data["type_id"]:
                    nodes[v.data["type_id"]]["members"]+=1
        # Member counts describe the whole type partition, not the currently
        # visible neighborhood. Also publish exact membership and participating endpoints.
        for node in nodes.values():
            node["member_ids"]=[]
            node["connected_members"]=0
        for v in revisions.values():
            if not v.data["withdrawn"]:
                nodes[group(v)]["member_ids"].append(v.id)
                if v.kind=="type" and v.data["type_id"]:
                    nodes[v.data["type_id"]]["member_ids"].append(v.id)
        for node in nodes.values(): node["member_ids"].sort()
        predicates=[]
        for v in revisions.values():
            if v.kind=="predicate":
                predicates.append({**pin(v),"contract":v.data.get("ontology")})
        assertions=[]
        groups=defaultdict(list)
        for v in revisions.values():
            if v.kind!="relation" or v.data["withdrawn"]:
                continue
            a,p,b=v.data["relation"]
            row={"assertion":pin(v),"source":pin(revisions[a]),"predicate":pin(revisions[p]),"target":pin(revisions[b])}
            assertions.append(row)
            groups[(group(revisions[a]),p,group(revisions[b]))].append(row)
        connected=defaultdict(set)
        for row in assertions:
            for key in ("source","target"):
                v=revisions[row[key]["id"]]
                if not v.data["withdrawn"]: connected[group(v)].add(v.id)
        for v in revisions.values():
            if v.kind=="type" and v.data["type_id"] and v.id in connected[group(v)]:
                connected[v.data["type_id"]].add(v.id)
        for key,ids in connected.items(): nodes[key]["connected_members"]=len(ids)
        edges=[]
        for (a,p,b),rows in sorted(groups.items()):
            edges.append({"source":a,"predicate":p,"target":b,"assertions":len(rows),
                          "distinct_pairs":len({(x["source"]["id"],x["target"]["id"]) for x in rows}),
                          "assertion_ids":sorted(x["assertion"]["id"] for x in rows)})
        # Keep conceptual type-to-type assertions distinct from instance aggregation.
        conceptual=[x for x in assertions if x["source"]["kind"]==x["target"]["kind"]=="type"]
        return {"version":2,"head":head,"objects":[pin(v) for v in sorted(revisions.values(),key=lambda v:v.id)],"nodes":sorted(nodes.values(),key=lambda x:(x["code"],x["id"])),
                "predicates":sorted(predicates,key=lambda x:(x["code"],x["id"])),
                "edges":edges,"assertions":sorted(assertions,key=lambda x:x["assertion"]["id"]),
                "type_assertions":sorted(conceptual,key=lambda x:x["assertion"]["id"])}
