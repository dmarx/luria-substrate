const test=require("node:test"),assert=require("node:assert/strict");
const layout=require("../templates/topology-force.js");
test("force layout is deterministic, finite, bounded and insensitive to edge order",()=>{
 const ids=["a","b","c","d"],edges=[{source:"a",target:"b"},{source:"b",target:"a"},{source:"a",target:"a"},{source:"b",target:"c"}],radii=new Map(ids.map(id=>[id,20]));
 const a=layout(ids,edges,850,570,radii),b=layout([...ids].reverse(),[...edges].reverse(),850,570,radii);
 assert.deepEqual(a,b);
 for(const p of a.values()){assert.ok(Number.isFinite(p.x)&&Number.isFinite(p.y));assert.ok(p.x>=42&&p.x<=808&&p.y>=42&&p.y<=528);}
 assert.equal(new Set([...a.values()].map(p=>p.x+","+p.y)).size,4);
 assert.deepEqual(layout([],[],850,570,new Map()),new Map());
});
