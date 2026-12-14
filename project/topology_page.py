"""Presentation of the native-derived topology; no independent authority."""
from html import escape
import json
from luria_substrate.publication_templates import HTML
from luria_substrate.topology import topology

def render_topology(record):
    data=topology(record)
    # Script raw text is escaped against termination; only JSON, no code.
    payload=json.dumps(data,ensure_ascii=True,sort_keys=True,separators=(",",":")).replace("<","\\u003c").replace(">","\\u003e").replace("&","\\u0026")
    n=len(data["nodes"]); p=len(data["predicates"]); a=len(data["assertions"])
    return HTML(f"""<h1>Data model</h1>
<p>Native head {data['head']} · {n} definition, structural instance or unclassified groups · {p} predicate definitions (including withdrawn) · {a} live assertion identities.</p>
<p>Contract endpoints describe what is admitted; observed edges describe what is asserted, not truth or endorsement. Type definitions are displayed individually; their exact structural membership, if assigned, remains in the corresponding instance group. Type-to-type assertions are shown separately. No inferred inheritance.</p>
<p><a href="data-dictionary.html">Data dictionary</a> · <a href="data-model.json">Download exact topology JSON</a></p>
<div id="topology-app"><p>Interactive topology requires JavaScript. The complete assertion inventory is available in the JSON projection.</p></div>
<script id="topology-data" type="application/json">{payload}</script>
<script src="topology-force.js" defer></script>
<script src="data-model.js" defer></script>"""),data
