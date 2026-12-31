// Run with Node 22+: node web/toys/check-physics.mjs
// No browser, packages or prerecorded states. Failures throw and exit nonzero.
import assert from 'node:assert/strict';
import {performance} from 'node:perf_hooks';
import {GrowthSim,PRESETS} from './growth-sim.mjs';
import {CortexSim} from './cortex-sim.mjs';

const started=performance.now(),report={growth:[],cortex:[]};
function checkSheet(s) {
  const incidence=new Map();
  for(const v of s.vertices)assert.ok([...v.p,...v.v,...v.uv,v.paint].every(Number.isFinite));
  for(const t of s.triangles) {
    assert.equal(new Set(t).size,3);
    const [a,b,c]=t.map(i=>s.vertices[i].p),u=b.map((x,k)=>x-a[k]),v=c.map((x,k)=>x-a[k]);
    const n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]];
    assert.ok(Math.hypot(...n)>1e-9,'nondegenerate live triangle');
    t.forEach((a,k)=>{const b=t[(k+1)%3],id=[a,b].sort((a,b)=>a-b).join(':');if(!incidence.has(id))incidence.set(id,[]);incidence.get(id).push(a<b?1:-1);});
  }
  for(const signs of incidence.values()){assert.ok(signs.length<=2,'manifold edge');if(signs.length===2)assert.equal(signs[0]+signs[1],0,'consistent orientation');}
  assert.equal(s.vertices.length-incidence.size+s.triangles.length,1,'conforming disk Euler characteristic');
}
// Compute shape directly from positions; do not accept a self-reported diagnostic as proof.
function variance(s){const zs=s.vertices.map(v=>v.p[2]),mean=zs.reduce((a,b)=>a+b,0)/zs.length;return zs.reduce((a,b)=>a+(b-mean)**2,0)/zs.length;}
for(const preset of Object.keys(PRESETS))for(const collision of [false,true]) {
  const s=new GrowthSim({preset,collision}),vertices=s.vertices.length,triangles=s.triangles.length,initialVariance=variance(s);
  for(let i=0;i<10;i++){s.step(100);checkSheet(s);}
  assert.ok(s.vertices.length>vertices+20);assert.ok(s.triangles.length>triangles+30);assert.ok(s.splits>0&&s.flips>0);
  assert.ok(variance(s)>initialVariance*4,'out-of-plane growth response');
  if(!collision)assert.equal(s.contacts,0);
  const before=s.vertices.map(v=>[...v.p]),paint=s.vertices.reduce((sum,v)=>sum+v.paint,0);
  assert.ok(s.paintAt(s.vertices.at(-1).p,.3,.6)>0);
  assert.ok(s.vertices.reduce((sum,v)=>sum+v.paint,0)>paint);
  assert.deepEqual(s.vertices.map(v=>v.p),before,'brush edits growth, not geometry');
  report.growth.push({preset,collision,...s.stats()});
}
// The switch must act on the same actual state, not just on its label.
const rep=new GrowthSim(),a=rep.vertices.findIndex(v=>!v.fixed),b=rep.vertices.findIndex((v,i)=>i>a&&!v.fixed&&!rep.excluded[a].has(i));
rep.vertices[b].p=rep.vertices[a].p.map((x,k)=>x+(k===2?.03:0));rep.step();assert.ok(rep.contacts>0);
rep.collision=false;rep.step();assert.equal(rep.contacts,0);
// Seed reproducibility; the random state only breaks symmetry, not prerecorded geometry.
const s1=new GrowthSim({seed:7}),s2=new GrowthSim({seed:7}),s3=new GrowthSim({seed:8});
assert.deepEqual(s1.vertices,s2.vertices);assert.notDeepEqual(s1.vertices,s3.vertices);

// Independent triangle orientations and boundary Fourier spectrum.
function geometry(s){
  let min=Infinity;
  for(let j=0;j<s.triangles.length;j++) {
    const [a,b,c]=s.triangles[j].map(i=>s.positions[i]);
    const det=(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
    assert.ok(Number.isFinite(det)&&det>0,'positive actual triangle orientation');
    min=Math.min(min,det/(2*s.elements[j].area));
  }
  assert.ok(s.positions.flat().every(Number.isFinite));
  const n=s.boundary.length,rs=s.boundary.map(i=>Math.hypot(...s.positions[i])),mean=rs.reduce((a,b)=>a+b)/n;
  const ds=rs.map(r=>r-mean);let power=0,mode=0;
  for(let k=3;k<=Math.floor(n/3);k++){let re=0,im=0;for(let j=0;j<n;j++){re+=ds[j]*Math.cos(2*Math.PI*k*j/n);im+=ds[j]*Math.sin(2*Math.PI*k*j/n);}if(re*re+im*im>power){power=re*re+im*im;mode=k;}}
  return {minAreaRatio:min,amplitude:Math.sqrt(ds.reduce((a,b)=>a+b*b,0)/n),mode};
}
for(const thickness of [.08,.16,.28]) {
  const s=new CortexSim({thickness}),initial=geometry(s);
  for(let i=0;i<20;i++){s.step(500);geometry(s);}
  const measured=geometry(s);assert.ok(measured.amplitude>initial.amplitude*10,'emergent radial buckling');
  report.cortex.push({thickness,...measured,steps:s.steps});
}
const [thin,medium,thick]=report.cortex;
assert.ok(thin.mode>medium.mode&&thin.mode>thick.mode,'thinner cortex has finer folds in the matched probe');
assert.ok(Math.max(...report.cortex.map(s=>s.amplitude))-Math.min(...report.cortex.map(s=>s.amplitude))>.02,'thickness changes amplitude');
for(const thickness of [.08,.28])for(const ratio of [1,12]){const s=new CortexSim({thickness,ratio});s.step(700);geometry(s);}
// Growth-free equilibrium control, and finite-difference check of the actual elastic force.
const control=new CortexSim({growth:1});control.step(500);
assert.ok(control.positions.every((p,i)=>Math.hypot(...p.map((x,k)=>x-control.reference[i][k]))<1e-10));
const fem=new CortexSim();fem.progress=.35;const {f}=fem.forces();let gradientError=0;
for(const i of [13,327,510,630])for(let k=0;k<2;k++) {
  const old=fem.positions[i][k],eps=1e-6;fem.positions[i][k]=old+eps;const plus=fem.forces().energy;
  fem.positions[i][k]=old-eps;const minus=fem.forces().energy;fem.positions[i][k]=old;
  gradientError=Math.max(gradientError,Math.abs(-(plus-minus)/(2*eps)-f[i][k]));
}
assert.ok(gradientError<1e-6,'analytic Neo-Hookean force agrees with energy difference');
report.gradientError=gradientError;report.seconds=(performance.now()-started)/1000;
console.log(JSON.stringify(report,null,2));
