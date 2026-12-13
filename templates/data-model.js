(() => {
"use strict";
const root=document.getElementById("topology-app"), raw=document.getElementById("topology-data");
if(!root||!raw)return;
const data=JSON.parse(raw.textContent), nodes=new Map(data.nodes.map(n=>[n.id,n])), preds=new Map(data.predicates.map(p=>[p.id,p])), assertions=new Map(data.assertions.map(a=>[a.assertion.id,a]));
const el=(tag,text,parent)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(parent)parent.append(x);return x;};
const label=id=>nodes.get(id)?.code||preds.get(id)?.code||id;
const txLink=(p,parent)=>{const a=el("a",p.code+" @"+p.revision,parent);a.href="history.html";a.title=p.id+" · transaction "+p.commit;return a;};
root.replaceChildren();
const controls=el("div",undefined,root);
function select(title,options){const l=el("label",title+" ",controls),s=el("select",undefined,l);for(const [v,t] of options){const o=el("option",t,s);o.value=v;}return s;}
const mode=select("View",[["realized","Realized relationships"],["schema","Declared contracts"],["conceptual","Type-to-type assertions"]]);
const layout=select("Layout",[["directional","Directional"],["force","Force network"]]);
const focus=select("Type",[["","All groups"],...data.nodes.map(n=>[n.id,n.code+(n.withdrawn?" (withdrawn)":"")])]);
const pred=select("Predicate",[["","All predicates"],...data.predicates.map(p=>[p.id,p.code+(p.withdrawn?" (withdrawn)":"")])]);
const dir=select("Direction",[["both","Both"],["out","Outgoing"],["in","Incoming"]]);
const summary=el("p",undefined,root), graph=el("div",undefined,root), matrix=el("div",undefined,root), detail=el("section",undefined,root);
graph.style.overflow="auto";matrix.style.overflow="auto";
const ns="http://www.w3.org/2000/svg";
const svg=(tag,attrs,parent)=>{const x=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))x.setAttribute(k,v);if(parent)parent.append(x);return x;};
function inspect(rows){
detail.replaceChildren();el("h2","Supporting assertions",detail);
if(!rows.length){el("p","No observed assertions in this selection.",detail);return;}
for(const row of rows){const p=el("p",undefined,detail);txLink(row.source,p);p.append(" — ");txLink(row.predicate,p);p.append(" → ");txLink(row.target,p);p.append(" · ");txLink(row.assertion,p);p.append(" · "+row.assertion.id+(row.source.withdrawn||row.target.withdrawn||row.predicate.withdrawn?" · withdrawn endpoint/definition":""));}
}
function draw(){
graph.replaceChildren();matrix.replaceChildren();detail.replaceChildren();
const f=focus.value,p=pred.value,d=dir.value;
const match=(a,b)=>!f||(d!=="in"&&a===f)||(d!=="out"&&b===f);
layout.disabled=mode.value==="schema";
if(mode.value==="schema"){
 const table=el("table",undefined,matrix),h=el("tr",undefined,table);["Predicate","Allowed sources","Allowed targets","Definition"].forEach(x=>el("th",x,h));
 let count=0;
 for(const v of data.predicates){if(p&&v.id!==p)continue;const c=v.contract;
 const source=c?.source_types,target=c?.target_types;
 if(f&&c&&!((d!=="in"&&(source===null||source.includes(f)))||(d!=="out"&&(target===null||target.includes(f)))))continue;
 const row=el("tr",undefined,table);el("td",v.code,row);const fmt=x=>x===undefined?"No contract":x===null?"Unrestricted":x.length?x.map(label).join(", "):"None";
 el("td",fmt(source),row);el("td",fmt(target),row);el("td","@"+v.revision+(v.withdrawn?" · withdrawn":""),row);count++;
 }
 summary.textContent=count+" predicate definitions. Unrestricted endpoints are not expanded into hypothetical edges.";return;
}
const conceptual=mode.value==="conceptual";
const rows=conceptual?data.type_assertions.filter(a=>(!p||a.predicate.id===p)&&match(a.source.id,a.target.id)).map(a=>({source:a.source.id,target:a.target.id,predicate:a.predicate.id,assertions:1,assertion_ids:[a.assertion.id]})):data.edges.filter(a=>(!p||a.predicate===p)&&match(a.source,a.target));
const pairs=new Map();
for(const e of rows){const k=e.source+"|"+e.target;if(!pairs.has(k))pairs.set(k,{source:e.source,target:e.target,predicates:new Set(),ids:[]});const v=pairs.get(k);v.predicates.add(e.predicate);v.ids.push(...e.assertion_ids);}
const used=[...new Set(rows.flatMap(e=>[e.source,e.target]))].sort((a,b)=>label(a).localeCompare(label(b)));
summary.textContent=used.length+" connected groups · "+pairs.size+" directed pairs · "+new Set(rows.map(e=>e.predicate)).size+" distinct predicates · "+rows.reduce((s,e)=>s+e.assertions,0)+" assertion identities";
if(!used.length){el("p","No relationships match the selection.",graph);return;}
if(layout.value==="force"){
 const width=Math.max(850,Math.ceil(Math.sqrt(used.length))*180),height=Math.max(570,Math.ceil(Math.sqrt(used.length))*155);
 const radius=new Map(used.map(id=>[id,Math.min(28,12+Math.sqrt(nodes.get(id)?.members||0)*1.3)]));
 const positions=globalThis.topologyForceLayout(used,[...pairs.values()],width,height,radius);
 el("p","Force network: node size represents current member count; edge width represents assertion count. Arrowheads show direction. Drag a node to rearrange; click or keyboard-select it to focus. Spatial proximity is a layout heuristic, not semantic similarity.",graph);
 const g=svg("svg",{viewBox:"0 0 "+width+" "+height,width,role:"group","aria-label":"Interactive force-directed relationship network"},graph);
 g.style.touchAction="none";g.style.maxWidth="none";
 const defs=svg("defs",{},g),marker=svg("marker",{id:"force-arrow",markerWidth:7,markerHeight:7,refX:6,refY:3.5,orient:"auto"},defs);svg("path",{d:"M0 0 L7 3.5 L0 7Z",fill:"#64748b"},marker);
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
  const path=svg("path",{d:geometry(v),fill:"none",stroke:"#64748b","stroke-width":Math.min(5,1+Math.log2(v.ids.length)),opacity:.7,"marker-end":"url(#force-arrow)",tabindex:0,role:"button","aria-label":label(v.source)+" to "+label(v.target)+": "+v.ids.length+" assertions"},g);
  const title=svg("title",{},path);title.textContent=label(v.source)+" → "+label(v.target)+": "+[...v.predicates].map(label).join(", ");
  const open=()=>inspect(v.ids.map(id=>assertions.get(id)));
  path.addEventListener("click",open);path.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();open();}});path.style.cursor="pointer";paths.push([v,path]);
 }
 function refresh(){for(const [v,path] of paths)path.setAttribute("d",geometry(v));for(const [id,group] of groups){const p=positions.get(id);group.setAttribute("transform","translate("+p.x+" "+p.y+")");}}
 for(const id of used){
  const node=nodes.get(id),r=radius.get(id),p=positions.get(id);
  const group=svg("g",{transform:"translate("+p.x+" "+p.y+")",tabindex:0,role:"button","aria-label":"Focus "+label(id)},g);
  group.style.cursor="grab";groups.push([id,group]);
  svg("circle",{r,fill:node?.withdrawn?"#94a3b8":id.startsWith("kind:")?"#b45309":"#0d9488","fill-opacity":.8,stroke:"currentColor","stroke-width":id===f?3:1},group);
  const count=svg("text",{"text-anchor":"middle",y:4,fill:"white","font-size":11},group);count.textContent=node?.members??0;
  const t=svg("text",{"text-anchor":"middle",y:r+13,fill:"currentColor","font-size":11,"pointer-events":"none"},group);t.textContent=label(id);
  svg("title",{},group).textContent=label(id)+(node?.withdrawn?" (withdrawn)":"")+" · "+(node?.members??0)+" members";
  const choose=()=>{focus.value=id;draw();};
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
const defs=svg("defs",{},g),marker=svg("marker",{id:"topology-arrow",markerWidth:8,markerHeight:8,refX:7,refY:4,orient:"auto"},defs);svg("path",{d:"M0 0 L8 4 L0 8Z",fill:"currentColor"},marker);
const ys=new Map(used.map((id,i)=>[id,35+i*38]));
for(const v of pairs.values()){
 const y1=ys.get(v.source),y2=ys.get(v.target),path=svg("path",{d:"M250 "+y1+" C420 "+y1+" 430 "+y2+" 600 "+y2,fill:"none",stroke:"#64748b","stroke-width":Math.min(5,1+Math.log2(v.ids.length)),opacity:.6,"marker-end":"url(#topology-arrow)"},g);
 const title=svg("title",{},path);title.textContent=label(v.source)+" → "+label(v.target)+": "+v.predicates.size+" predicates, "+v.ids.length+" assertions";path.addEventListener("click",()=>inspect(v.ids.map(id=>assertions.get(id))));path.style.cursor="pointer";
}
for(const id of used){for(const x of [5,600]){const y=ys.get(id);svg("rect",{x,y:y-14,width:245,height:28,rx:5,fill:"#64748b","fill-opacity":.12,stroke:"#64748b"},g);const t=svg("text",{x:x+7,y:y+4,fill:"currentColor","font-size":11},g);t.textContent=label(id);}}
}
const table=el("table",undefined,matrix);el("caption","Source rows → target columns; distinct predicates / assertion identities",table);
const head=el("tr",undefined,table);el("th","Source / target",head);for(const b of used)el("th",label(b),head);
for(const a of used){const tr=el("tr",undefined,table);el("th",label(a),tr);for(const b of used){const td=el("td",undefined,tr),v=pairs.get(a+"|"+b);if(!v){td.textContent="·";continue;}const button=el("button",v.predicates.size+" / "+v.ids.length,td);button.title=[...v.predicates].map(label).join(", ");button.addEventListener("click",()=>inspect(v.ids.map(id=>assertions.get(id))));}}
}
for(const s of [mode,layout,focus,pred,dir])s.addEventListener("change",draw);
draw();
})();
