(() => {
"use strict";
const root=document.getElementById("topology-app"), raw=document.getElementById("topology-data");
if(!root||!raw)return;
const data=JSON.parse(raw.textContent), nodes=new Map(data.nodes.map(n=>[n.id,n])), preds=new Map(data.predicates.map(p=>[p.id,p])), assertions=new Map(data.assertions.map(a=>[a.assertion.id,a]));
const objects=new Map(data.objects.map(o=>[o.id,o]));
const el=(tag,text,parent)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(parent)parent.append(x);return x;};
const isDefinition=id=>Boolean(nodes.get(id)?.definition_id);
const definitionEdge=v=>isDefinition(v.source)||isDefinition(v.target);
const edgeColor=v=>definitionEdge(v)?"#9333ea":"#64748b";
const nodeColor=id=>nodes.get(id)?.withdrawn?"#94a3b8":isDefinition(id)?"#9333ea":id.startsWith("kind:")?"#b45309":"#0d9488";
const label=id=>nodes.get(id)?.code||preds.get(id)?.code||id;
const txLink=(p,parent)=>{const a=el("a",p.code+" @"+p.revision,parent);a.href="history.html";a.title=p.id+" · transaction "+p.commit;return a;};
root.replaceChildren();
const controls=el("div",undefined,root);
function select(title,options){const l=el("label",title+" ",controls),s=el("select",undefined,l);for(const [v,t] of options){const o=el("option",t,s);o.value=v;}return s;}
const mode=select("View",[["realized","Realized relationships"],["schema","Declared contracts"],["conceptual","Type-to-type assertions"]]);
const layout=select("Layout",[["force","Force network"],["directional","Directional"]]);
const focus=select("Type",[["","All groups"],...data.nodes.map(n=>[n.id,n.code+(n.withdrawn?" (withdrawn)":"")])]);
const pred=select("Predicate",[["","All predicates"],...data.predicates.map(p=>[p.id,p.code+(p.withdrawn?" (withdrawn)":"")])]);
const sizing=select("Node size",[["equal","Equal size"],["connected","Visible endpoints"],["members","All current members"]]);
const membersButton=el("button","Inspect selected group",controls);membersButton.type="button";
const dir=select("Direction",[["both","Both"],["out","Outgoing"],["in","Incoming"]]);
const legend=el("p",undefined,root);
for(const [color,name] of [["#9333ea","Type definition (diamond); definition-level edge (dashed)"],["#0d9488","Structural instance group"],["#b45309","Unclassified object group"],["#94a3b8","Withdrawn definition / ordinary edge"]]){
 const item=el("span",undefined,legend);item.style.display="inline-block";item.style.marginRight="1em";
 const dot=el("span","■ ",item);dot.style.color=color;item.append(name);
}
el("p","Definition-level edges touch a type definition; only the named conceptual-subtype-of predicate expresses conceptual subsumption. Colors do not assert a separate native metatype classification.",root);
const summary=el("p",undefined,root), graph=el("div",undefined,root), matrix=el("div",undefined,root), detail=el("section",undefined,root);
graph.style.overflow="auto";matrix.style.overflow="auto";
const ns="http://www.w3.org/2000/svg";
const svg=(tag,attrs,parent)=>{const x=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))x.setAttribute(k,v);if(parent)parent.append(x);return x;};
function inspect(rows){
detail.replaceChildren();el("h2","Supporting assertions",detail);
if(!rows.length){el("p","No observed assertions in this selection.",detail);return;}
for(const row of rows){const p=el("p",undefined,detail);txLink(row.source,p);p.append(" — ");txLink(row.predicate,p);p.append(" → ");txLink(row.target,p);p.append(" · ");txLink(row.assertion,p);p.append(" · "+row.assertion.id+(row.source.withdrawn||row.target.withdrawn||row.predicate.withdrawn?" · withdrawn endpoint/definition":""));}
}
function inspectMembers(id){
 detail.replaceChildren();const n=nodes.get(id);if(!n){el("p","Select a group first.",detail);return;}
 el("h2",n.code+" — member inventory",detail);
 el("p",n.members+" live members; "+n.connected_members+" participating in current assertions across all filters.",detail);
 if(n.definition_id){el("p","This node represents an individual type definition, not its instances.",detail);}
 else if(n.kind==="type"){el("p","Exact structural membership includes any classified type definitions; those definitions appear independently as relationship endpoints.",detail);}
 if(n.kind==="type"&&!n.definition_id&&!id.startsWith("kind:")){const a=el("a","Browse native type membership",detail);a.href="type-members-"+id+".html";}
 const table=el("table",undefined,detail),head=el("tr",undefined,table);for(const h of ["Code / identity","Native kind","Structural classification","Revision","Transaction"])el("th",h,head);
 for(const ident of n.member_ids){const o=objects.get(ident),row=el("tr",undefined,table);el("td",o.code+" · "+o.id,row);el("td",o.kind,row);el("td",o.type_id?label(o.type_id):"None",row);el("td",o.revision,row);el("td",o.commit,row);}
}
membersButton.addEventListener("click",()=>inspectMembers(focus.value));
function draw(){
graph.replaceChildren();matrix.replaceChildren();detail.replaceChildren();
const f=focus.value,p=pred.value,d=dir.value;
const schemaFocus=nodes.get(f)?.definition_id||f;
const match=(a,b)=>!f||(d!=="in"&&a===f)||(d!=="out"&&b===f);
membersButton.disabled=!f;
layout.disabled=mode.value==="schema";sizing.disabled=mode.value==="schema"||layout.value!=="force";
if(mode.value==="schema"){
 const table=el("table",undefined,matrix),h=el("tr",undefined,table);["Predicate","Allowed sources","Allowed targets","Definition"].forEach(x=>el("th",x,h));
 let count=0;
 for(const v of data.predicates){if(p&&v.id!==p)continue;const c=v.contract;
 const source=c?.source_types,target=c?.target_types;
 if(f&&c&&!((d!=="in"&&(source===null||source.includes(schemaFocus)))||(d!=="out"&&(target===null||target.includes(schemaFocus)))))continue;
 const row=el("tr",undefined,table);el("td",v.code,row);const fmt=x=>x===undefined?"No contract":x===null?"Unrestricted":x.length?x.map(label).join(", "):"None";
 el("td",fmt(source),row);el("td",fmt(target),row);el("td","@"+v.revision+(v.withdrawn?" · withdrawn":""),row);count++;
 }
 summary.textContent=count+" predicate definitions. Unrestricted endpoints are not expanded into hypothetical edges.";return;
}
const conceptual=mode.value==="conceptual";
const graphFocus=conceptual&&f&&!isDefinition(f)&&nodes.has("definition:"+f)?"definition:"+f:f;
const graphMatch=(a,b)=>!graphFocus||(d!=="in"&&a===graphFocus)||(d!=="out"&&b===graphFocus);
const rows=conceptual?data.type_assertions.filter(a=>(!p||a.predicate.id===p)&&graphMatch("definition:"+a.source.id,"definition:"+a.target.id)).map(a=>({source:"definition:"+a.source.id,target:"definition:"+a.target.id,predicate:a.predicate.id,assertions:1,assertion_ids:[a.assertion.id]})):data.edges.filter(a=>(!p||a.predicate===p)&&match(a.source,a.target));
const pairs=new Map();
for(const e of rows){const k=e.source+"|"+e.target;if(!pairs.has(k))pairs.set(k,{source:e.source,target:e.target,predicates:new Set(),ids:[]});const v=pairs.get(k);v.predicates.add(e.predicate);v.ids.push(...e.assertion_ids);}
const used=[...new Set(rows.flatMap(e=>[e.source,e.target]))].sort((a,b)=>label(a).localeCompare(label(b)));
summary.textContent=used.length+" connected groups · "+pairs.size+" directed pairs · "+new Set(rows.map(e=>e.predicate)).size+" distinct predicates · "+rows.reduce((s,e)=>s+e.assertions,0)+" assertion identities";
if(!used.length){el("p","No relationships match the selection.",graph);return;}
if(layout.value==="force"){
 const width=Math.max(1050,Math.ceil(Math.sqrt(used.length))*235),height=Math.max(750,Math.ceil(Math.sqrt(used.length))*205);
 const visible=new Map(used.map(id=>[id,new Set()]));
 for(const v of pairs.values())for(const aid of v.ids){const a=assertions.get(aid);for(const [id,endpoint] of [[v.source,a.source],[v.target,a.target]])if(!endpoint.withdrawn)visible.get(id).add(endpoint.id);}
 const countFor=id=>sizing.value==="members"?(nodes.get(id)?.members||0):visible.get(id).size;
 const radius=new Map(used.map(id=>[id,sizing.value==="equal"?17:Math.min(30,11+Math.sqrt(countFor(id))*1.4)]));
 const positions=globalThis.topologyForceLayout(used,[...pairs.values()],width,height,radius);
 el("p","Force network: choose equal size, visible live endpoints, or all current members. Circles are aggregate groups; diamonds are individual type definitions. Edge width represents assertion count. Hover or focus edges for predicates and counts. Drag nodes to rearrange; drag background to pan. Spatial proximity is a layout heuristic.",graph);
 const toolbar=el("div",undefined,graph),tooltip=el("div","Hover or focus an edge for its directed predicates.",graph);tooltip.setAttribute("role","status");tooltip.style.minHeight="3em";
 const g=svg("svg",{viewBox:"0 0 "+width+" "+height,width:"100%",height:600,role:"group","aria-label":"Interactive force-directed relationship network"},graph);
 g.style.touchAction="none";g.style.maxWidth="100%";g.style.border="1px solid currentColor";
 let view={x:0,y:0,w:width,h:height};
 function applyView(){g.setAttribute("viewBox",[view.x,view.y,view.w,view.h].join(" "));zoomLabel.textContent=Math.round(width/view.w*100)+"%";}
 function svgPoint(e){const point=g.createSVGPoint();point.x=e.clientX;point.y=e.clientY;return point.matrixTransform(g.getScreenCTM().inverse());}
 function zoom(factor,center={x:view.x+view.w/2,y:view.y+view.h/2}){const scale=Math.max(.2,Math.min(8,width/view.w*factor)),w=width/scale,h=height/scale;view={x:center.x-(center.x-view.x)*w/view.w,y:center.y-(center.y-view.y)*h/view.h,w,h};applyView();}
 for(const [name,fn] of [["Zoom in",()=>zoom(1.3)],["Zoom out",()=>zoom(1/1.3)],["Fit / reset",()=>{view={x:0,y:0,w:width,h:height};applyView();}]]){const btn=el("button",name,toolbar);btn.type="button";btn.addEventListener("click",fn);}
 const zoomLabel=el("span","100%",toolbar);
 g.addEventListener("wheel",e=>{e.preventDefault();zoom(Math.exp(-e.deltaY*.0015),svgPoint(e));},{passive:false});
 let pan=null;
 g.addEventListener("pointerdown",e=>{if(e.target!==g||e.button!==0)return;pan={x:e.clientX,y:e.clientY};g.setPointerCapture(e.pointerId);});
 g.addEventListener("pointermove",e=>{if(!pan)return;const m=g.getScreenCTM();view.x-=(e.clientX-pan.x)/m.a;view.y-=(e.clientY-pan.y)/m.d;pan={x:e.clientX,y:e.clientY};applyView();});
 for(const event of ["pointerup","pointercancel"])g.addEventListener(event,()=>{pan=null;});
 const defs=svg("defs",{},g);
 for(const [suffix,color] of [["ordinary","#64748b"],["definition","#9333ea"]]){
 const marker=svg("marker",{id:"force-arrow-"+suffix,markerWidth:7,markerHeight:7,refX:6,refY:3.5,orient:"auto"},defs);svg("path",{d:"M0 0 L7 3.5 L0 7Z",fill:color},marker);
 }
 const paths=[],groups=[];
 function geometry(v){
  const a=positions.get(v.source),b=positions.get(v.target),ra=radius.get(v.source),rb=radius.get(v.target);
  if(v.source===v.target)return "M "+(a.x-ra*.7)+" "+(a.y-ra*.7)+" C "+(a.x-ra*3)+" "+(a.y-ra*3)+" "+(a.x+ra*3)+" "+(a.y-ra*3)+" "+(a.x+ra*.7)+" "+(a.y-ra*.7);
  const dx=b.x-a.x,dy=b.y-a.y,d=Math.max(.01,Math.hypot(dx,dy)),ux=dx/d,uy=dy/d;
  const reverse=pairs.has(v.target+"|"+v.source),bend=reverse?Math.min(45,d*.2):0;
  const startX=a.x+ux*ra,startY=a.y+uy*ra,endX=b.x-ux*(rb+4),endY=b.y-uy*(rb+4);
  return "M "+startX+" "+startY+" Q "+((a.x+b.x)/2-uy*bend)+" "+((a.y+b.y)/2+ux*bend)+" "+endX+" "+endY;
 }
 for(const v of pairs.values()){
  const path=svg("path",{d:geometry(v),fill:"none",stroke:edgeColor(v),"stroke-dasharray":definitionEdge(v)?"6 3":"none","stroke-width":Math.min(5,1+Math.log2(v.ids.length)),opacity:.7,"marker-end":"url(#force-arrow-"+(definitionEdge(v)?"definition":"ordinary")+")",tabindex:0,role:"button","aria-label":label(v.source)+" to "+label(v.target)+": "+v.ids.length+" assertions"},g);
  const counts=new Map();for(const aid of v.ids){const id=assertions.get(aid).predicate.id;counts.set(id,(counts.get(id)||0)+1);}
  const description=label(v.source)+" → "+label(v.target)+": "+[...counts].sort((a,b)=>label(a[0]).localeCompare(label(b[0]))).map(([id,n])=>label(id)+" ("+n+")").join(", ");
  const title=svg("title",{},path);title.textContent=description;
  const hit=svg("path",{d:geometry(v),fill:"none",stroke:"transparent","stroke-width":16,"pointer-events":"stroke"},g);hit.style.cursor="pointer";
  const show=()=>{tooltip.textContent=description;path.setAttribute("opacity","1");path.setAttribute("stroke-width",Math.min(7,3+Math.log2(v.ids.length)));};
  const hide=()=>{tooltip.textContent="Hover or focus an edge for its directed predicates.";path.setAttribute("opacity",".7");path.setAttribute("stroke-width",Math.min(5,1+Math.log2(v.ids.length)));};
  for(const x of [path,hit]){x.addEventListener("pointerenter",show);x.addEventListener("pointerleave",hide);}path.addEventListener("focus",show);path.addEventListener("blur",hide);
  const open=()=>inspect(v.ids.map(id=>assertions.get(id)));
  path.addEventListener("click",open);path.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();open();}});path.style.cursor="pointer";hit.addEventListener("click",open);paths.push([v,path,hit]);
 }
 function refresh(){for(const [v,path,hit] of paths){const d=geometry(v);path.setAttribute("d",d);hit.setAttribute("d",d);}for(const [id,group] of groups){const p=positions.get(id);group.setAttribute("transform","translate("+p.x+" "+p.y+")");}}
 for(const id of used){
  const node=nodes.get(id),r=radius.get(id),p=positions.get(id);
  const group=svg("g",{transform:"translate("+p.x+" "+p.y+")",tabindex:0,role:"button","aria-label":"Focus "+label(id)},g);
  group.style.cursor="grab";groups.push([id,group]);
  const style={fill:nodeColor(id),"fill-opacity":.8,stroke:"currentColor","stroke-width":id===f?3:1};
  if(isDefinition(id))svg("path",{d:"M0 "+(-r)+" L"+r+" 0 L0 "+r+" L"+(-r)+" 0 Z",...style},group);
  else svg("circle",{r,...style},group);
  const count=svg("text",{"text-anchor":"middle",y:4,fill:"white","font-size":11},group);count.textContent=countFor(id);
  const t=svg("text",{"text-anchor":"middle",y:r+13,fill:"currentColor","font-size":11,"pointer-events":"none"},group);t.textContent=label(id);
  svg("title",{},group).textContent=label(id)+(node?.withdrawn?" (withdrawn)":"")+" · "+(node?.members??0)+" total live members; "+visible.get(id).size+" live endpoints in current filter";
  const choose=()=>{focus.value=id;draw();inspectMembers(id);};
  let drag=null;
  group.addEventListener("pointerdown",e=>{if(e.button!==0)return;drag={x:e.clientX,y:e.clientY,moved:false};group.setPointerCapture(e.pointerId);group.style.cursor="grabbing";});
  group.addEventListener("pointermove",e=>{if(!drag)return;if(Math.hypot(e.clientX-drag.x,e.clientY-drag.y)>4)drag.moved=true;if(!drag.moved)return;const point=g.createSVGPoint();point.x=e.clientX;point.y=e.clientY;const q=point.matrixTransform(g.getScreenCTM().inverse());p.x=Math.max(r+20,Math.min(width-r-20,q.x));p.y=Math.max(r+20,Math.min(height-r-20,q.y));refresh();});
  group.addEventListener("pointerup",()=>{const moved=drag?.moved;drag=null;group.style.cursor="grab";if(!moved)choose();});
  group.addEventListener("pointercancel",()=>{drag=null;group.style.cursor="grab";});
  group.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();choose();}});
 }
}else{
const height=Math.max(150,used.length*38+50),width=850;
const g=svg("svg",{viewBox:"0 0 "+width+" "+height,width:"850",role:"img","aria-label":"Directed relationship graph, source groups on left and target groups on right"},graph);
const defs=svg("defs",{},g);
for(const [suffix,color] of [["ordinary","#64748b"],["definition","#9333ea"]]){
 const marker=svg("marker",{id:"topology-arrow-"+suffix,markerWidth:8,markerHeight:8,refX:7,refY:4,orient:"auto"},defs);svg("path",{d:"M0 0 L8 4 L0 8Z",fill:color},marker);
}
const ys=new Map(used.map((id,i)=>[id,35+i*38]));
for(const v of pairs.values()){
 const y1=ys.get(v.source),y2=ys.get(v.target),path=svg("path",{d:"M250 "+y1+" C420 "+y1+" 430 "+y2+" 600 "+y2,fill:"none",stroke:edgeColor(v),"stroke-dasharray":definitionEdge(v)?"6 3":"none","stroke-width":Math.min(5,1+Math.log2(v.ids.length)),opacity:.6,"marker-end":"url(#topology-arrow-"+(definitionEdge(v)?"definition":"ordinary")+")"},g);
 const title=svg("title",{},path);title.textContent=label(v.source)+" → "+label(v.target)+": "+v.predicates.size+" predicates, "+v.ids.length+" assertions";path.addEventListener("click",()=>inspect(v.ids.map(id=>assertions.get(id))));path.style.cursor="pointer";
}
for(const id of used){for(const x of [5,600]){const y=ys.get(id);svg("rect",{x,y:y-14,width:245,height:28,rx:5,fill:nodeColor(id),"fill-opacity":.12,stroke:nodeColor(id),"stroke-dasharray":isDefinition(id)?"5 2":"none"},g);const t=svg("text",{x:x+7,y:y+4,fill:"currentColor","font-size":11},g);t.textContent=label(id);}}
}
const table=el("table",undefined,matrix);el("caption","Source rows → target columns; distinct predicates / assertion identities",table);
const head=el("tr",undefined,table);el("th","Source / target",head);for(const b of used)el("th",label(b),head);
for(const a of used){const tr=el("tr",undefined,table);el("th",label(a),tr);for(const b of used){const td=el("td",undefined,tr),v=pairs.get(a+"|"+b);if(!v){td.textContent="·";continue;}const button=el("button",v.predicates.size+" / "+v.ids.length,td);button.title=(definitionEdge(v)?"Definition-level: ":"")+[...v.predicates].map(label).join(", ");if(definitionEdge(v)){button.style.borderColor="#9333ea";button.style.borderStyle="dashed";}button.addEventListener("click",()=>inspect(v.ids.map(id=>assertions.get(id))));}}
}
for(const s of [mode,layout,sizing,focus,pred,dir])s.addEventListener("change",draw);
draw();
})();
