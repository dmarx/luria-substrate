/* Deterministic, bounded force layout. Geometry only; no ontology inference. */
(function (root) {
"use strict";
function forceLayout(ids, edges, width, height, radii) {
    const ordered=[...ids].sort(), n=ordered.length;
    const pos=new Map(ordered.map((id,i)=>{
        const angle=i*2.399963229728653, radius=Math.min(width,height)*.36*Math.sqrt((i+.5)/Math.max(1,n));
        return [id,{x:width/2+radius*Math.cos(angle),y:height/2+radius*Math.sin(angle)}];
    }));
    const links=new Map();
    for(const e of edges){
        if(e.source===e.target)continue;
        const key=JSON.stringify([e.source,e.target].sort());
        links.set(key,JSON.parse(key));
    }
    const springs=[...links.entries()].sort((a,b)=>a[0]<b[0]?-1:a[0]>b[0]?1:0).map(x=>x[1]);
    const clamp=(v,lo,hi)=>Math.max(lo,Math.min(hi,v));
    for(let k=0;k<260;k++){
        const delta=new Map(ordered.map(id=>[id,{x:0,y:0}]));
        for(let i=0;i<n;i++)for(let j=i+1;j<n;j++){
            const a=ordered[i],b=ordered[j],u=pos.get(a),v=pos.get(b);
            let dx=v.x-u.x,dy=v.y-u.y;
            if(Math.hypot(dx,dy)<.01){dx=.01;dy=.01;}
            const d=Math.hypot(dx,dy),min=radii.get(a)+radii.get(b)+20;
            const force=2600/Math.max(16,d*d)+Math.max(0,min-d)*.12;
            const x=dx/d*force,y=dy/d*force;
            delta.get(a).x-=x;delta.get(a).y-=y;delta.get(b).x+=x;delta.get(b).y+=y;
        }
        for(const [a,b] of springs){
            const u=pos.get(a),v=pos.get(b),dx=v.x-u.x,dy=v.y-u.y,d=Math.max(.01,Math.hypot(dx,dy));
            const rest=105+radii.get(a)+radii.get(b);
            const f=(d-rest)*.018,x=dx/d*f,y=dy/d*f;
            delta.get(a).x+=x;delta.get(a).y+=y;delta.get(b).x-=x;delta.get(b).y-=y;
        }
        const cool=1-.85*k/259;
        for(const id of ordered){
            const v=pos.get(id),f=delta.get(id),margin=radii.get(id)+22;
            v.x=clamp(v.x+clamp(f.x+(width/2-v.x)*.003,-14,14)*cool,margin,width-margin);
            v.y=clamp(v.y+clamp(f.y+(height/2-v.y)*.003,-14,14)*cool,margin,height-margin);
        }
    }
    return pos;
}
if(typeof module!=="undefined"&&module.exports)module.exports=forceLayout;
else root.topologyForceLayout=forceLayout;
})(typeof globalThis!=="undefined"?globalThis:this);
