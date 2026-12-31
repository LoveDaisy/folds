/** Offline integration checks, including an independent DFT and render upload audit. */
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {loadStudy,getFrame,pointAt,materialAngleUnion,actualLoads,ringPair,EAR_PRESETS,visibleMode,ATTACHMENT_CASES,ATTACHMENT_LOADS,attachmentID,nextSeed,formatNumber,EDGE_PRESETS,stabilityCase,stabilityFrame} from './model.mjs';
import {surfaceVertices,cameraMatrix} from './render.mjs';

const base=new URL('./',import.meta.url);
globalThis.location={href:base.href};
globalThis.fetch=async url=>{
  const path=new URL(url,base);assert.equal(path.protocol,'file:','No network dependency');
  try{return new Response(await readFile(path));}catch{return new Response('',{status:404});}
};
const study=await loadStudy();
let count=0,maxRMS=0,maxPower=0,maxFloatError=0,invalid=0,restarts=0;
const check=(kind,id,g)=>{
  const f=getFrame(study,kind,id,g);assert.ok(f);
  const zs=Array.from(f.outer,v=>f.positions[3*v+2]);
  const mean=zs.reduce((a,b)=>a+b,0)/zs.length;
  const rms=Math.sqrt(zs.reduce((a,z)=>a+(z-mean)**2,0)/zs.length);
  assert.ok(Math.abs(rms-f.rim.rms)<1e-14);
  if(['ring','edge'].includes(kind)){
    maxRMS=Math.max(maxRMS,Math.abs(rms-f.status.rim_rms));assert.ok(Math.abs(rms-f.status.rim_rms)<1e-7);
    let peak=1,pmax=0,powerSum=0;
    for(let k=1;k<=zs.length/2;k++){
      let re=0,im=0;for(let j=0;j<zs.length;j++){const a=2*Math.PI*k*j/zs.length;re+=(zs[j]-mean)*Math.cos(a);im+=(zs[j]-mean)*Math.sin(a);}
      const power=(k===zs.length/2?1:2)*(re*re+im*im)/zs.length**2;
      maxPower=Math.max(maxPower,Math.abs(power-f.status.power[k]));assert.ok(Math.abs(power-f.status.power[k])<1e-7);powerSum+=power;
      if(power>pmax){peak=k;pmax=power;}
    }
    assert.ok(Math.abs(powerSum-rms*rms)<1e-14);
    assert.equal(visibleMode(f),rms<.001?null:peak);
  }else{
    assert.equal(f.valid,f.status.display_valid);assert.deepEqual(f.lambda,(kind==='attachment'?study.attachment:study.ear).get(id).face_lambda[f.fi]);
    const t=(kind==='attachment'?study.attachment:study.ear).get(id),area=t.face_area0.reduce((a,v,j)=>a+v*f.lambda[j]**2,0);
    assert.ok(Math.abs(area-f.status.target_area)<1e-12);
    assert.ok(Math.abs(area/t.face_area0.reduce((a,b)=>a+b,0)-1-g)<1e-12);
    if(f.provenance?.source_case)restarts++;
  }
  const vertices=surfaceVertices(f),flat=surfaceVertices(f,true);
  assert.equal(vertices.length,f.faces.length*7);
  f.faces.forEach((id,j)=>{
    for(let k=0;k<3;k++){
      const raw=f.positions[3*id+k],uploaded=vertices[j*7+k];
      assert.equal(uploaded,Math.fround(raw),'GPU positions must be original coordinates');maxFloatError=Math.max(maxFloatError,Math.abs(raw-uploaded));
      assert.equal(flat[j*7+k],k===2?0:Math.fround(f.X[id*2+k]),'Input plane is material X, not flattened output');
    }
    assert.ok(Number.isFinite(vertices[j*7+3]));
  });
  for(const fraction of [0,.25,.5,.75,1]){
    const p=pointAt(f,fraction);assert.deepEqual(p.xyz,Array.from(f.positions.slice(p.id*3,p.id*3+3)));assert.equal(p.theta,f.materialAngles[p.id]);
  }
  for(const id of f.outer)assert.equal(pointAt(f,f.materialAngles[id]).id,id,'Every stored material vertex is independently reachable');
  if(['ring','edge'].includes(kind))assert.equal(pointAt(f,2*Math.PI).id,f.outer[0],'360° closes at original first material point');
  for(const fixed of f.fixed)for(let k=0;k<3;k++)assert.ok(Math.abs(f.positions[fixed*3+k]-(k===2?0:f.X[fixed*2+k]))<1e-7);
  if(!f.valid)invalid++;count++;
};
for(const run of study.ring.index.runs){
  for(const s of run.frames)check('ring',run.id,s.g);
  for(const [file,hash]of Object.entries(run.archive_sha256)){
    const bytes=await readFile(new URL(`../experiments/ring/data/v1/${run.archive}/${file}`,base));
    assert.equal(createHash('sha256').update(bytes).digest('hex'),hash);
  }
}
for(const [id,t]of study.ear){
  for(const s of t.frames)check('ear',id,s.area_excess);
  if(t.provenance?.source_case){const p=t.provenance;
    for(const [file,hash]of Object.entries(p.source_sha256))assert.equal(createHash('sha256').update(await readFile(new URL(`../experiments/ear/data/${p.source_matrix}/${p.source_case}/${file}`,base))).digest('hex'),hash);
  }
}
// Attachment: audit all archived frames, not only the selected successful four.
for(const [id,t]of study.attachment){
  for(const s of t.frames)check('attachment',id,s.area_excess);
  const area0=t.F.map(([a,b,c])=>Math.abs((t.X[b][0]-t.X[a][0])*(t.X[c][1]-t.X[a][1])-(t.X[b][1]-t.X[a][1])*(t.X[c][0]-t.X[a][0]))/2);
  for(let i=0;i<area0.length;i++)assert.ok(Math.abs(area0[i]-t.face_area0[i])<1e-15);
  for(let li=0;li<t.config.area_excess.length;li++){
    const q=t.config.area_excess[li],total=area0.reduce((s,a,j)=>s+a*t.face_lambda_schedule[li][j]**2,0);
    assert.ok(Math.abs(total-(1+q)*area0.reduce((s,a)=>s+a,0))<1e-12,'Independently computed equal target area');
    for(let j=0;j<t.F.length;j++)assert.ok(Math.abs(t.face_lambda_schedule[li][j]-Math.exp(t.growth_amplitudes[li]*Math.exp(-t.face_distance[j]/t.config.width)))<1e-12,'Input colour uses actual length growth');
  }
  if(t.provenance?.source_case){const p=t.provenance,source=study.attachment.get(`${p.source_matrix}/${p.source_case}`);
    assert.equal(p.source_load_index,source.frames[p.source_frame].load_index);
    const history=JSON.parse(await readFile(new URL(`../experiments/attachment/data/${id}/history.json`,base)));
    assert.equal(history.extra.provenance.source_frame,p.source_frame);
    for(const [file,hash]of Object.entries(p.source_sha256))assert.equal(createHash('sha256').update(await readFile(new URL(`../experiments/attachment/data/${p.source_matrix}/${p.source_case}/${file}`,base))).digest('hex'),hash);
  }
}
for(const control of ['primary','mirror','seed43'])for(const diagonal of ['alternating',...(control==='primary'?['backward']:[])]){
  const state={control,diagonal,source:'selected',g:.4};
  const ts=ATTACHMENT_CASES.map(b=>study.attachment.get(attachmentID(study,b,state)));
  for(const t of ts){assert.deepEqual(t.X,ts[0].X);assert.deepEqual(t.noise_full_z,ts[0].noise_full_z);
    for(let i=0;i<t.X.length;i++)assert.equal(t.noise_applied_z[i],t.fixed_mask[i]?0:t.noise_full_z[i]);
  }
  assert.deepEqual(ts[0].noise_full_z,study.attachment.get(control==='primary'?'v1/F05-G05':`controls-v1/F05-G05-${control}`).noise_full_z,'Changing triangulation keeps vertex noise');
  assert.deepEqual(ts[0].fixed_mask,ts[1].fixed_mask,'G does not change actual fixed set');
  assert.deepEqual(ts[2].fixed_mask,ts[3].fixed_mask);
  assert.deepEqual(ts[0].face_lambda_schedule,ts[2].face_lambda_schedule,'F does not change input growth');
  assert.deepEqual(ts[1].face_lambda_schedule,ts[3].face_lambda_schedule);
  for(const q of ATTACHMENT_LOADS){state.g=q;for(const b of ATTACHMENT_CASES){
    const id=attachmentID(study,b,state),f=getFrame(study,'attachment',id,q);assert.ok(f?.valid);assert.equal(f.g,q);
    const row=study.attachmentComparison.rows.find(r=>`${r.directory}/${r.case}`===id&&r.area_excess===q);assert.equal(f.fi,row.frame);
  }}
}
const attachmentState={control:'primary',diagonal:'alternating',source:'original',g:.4};
assert.equal(getFrame(study,'attachment',attachmentID(study,'F10-G05',attachmentState),.4),null);
attachmentState.g=.05;assert.equal(getFrame(study,'attachment',attachmentID(study,'F10-G05',attachmentState),.05).valid,false);
assert.equal(nextSeed(study,.00005,19),41);assert.equal(nextSeed(study,.00005,41),19);assert.equal(nextSeed(study,.00005,7),19);
for(let i=0,seed=19;i<12;i++){seed=nextSeed(study,.00005,seed);assert.notEqual(seed,7);}
assert.equal(formatNumber(.0000243,4),'2.430e-5');assert.equal(formatNumber(-.000000001,4),'-1.000e-9');assert.equal(formatNumber(-0,4),'0.0000');assert.equal(formatNumber(0,4),'0.0000');
for(const az of [-3,-1,0,1,3])for(const el of [-1.3,0,.57,1.3]){
  const m=cameraMatrix({az,el}),column=i=>[m[i*3],m[i*3+1],m[i*3+2]],dot=(a,b)=>a.reduce((v,x,i)=>v+x*b[i],0);
  for(let i=0;i<3;i++)for(let j=0;j<3;j++)assert.ok(Math.abs(dot(column(i),column(j))-(i===j?1:0))<1e-7);
  const [a,b,c]=[column(0),column(1),column(2)],cross=[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
  assert.ok(Math.abs(dot(cross,c)-1)<1e-7,'Camera must preserve handedness and xyz scale');
}
assert.equal(getFrame(study,'ring','map-b20u-s19',.18),null,'Missing seed stays missing');
assert.equal(getFrame(study,'ear','continuations-v1/narrow-refined',.4),null,'No lower-load substitute');
assert.equal(getFrame(study,'ring','map-b50u-s7',.015),null,'No interpolated frame');
assert.deepEqual(ringPair({scenario:'step'}),['map-b200u-s7','sensitivity-halfstep']);
const pair=ringPair({scenario:'step'}).map(id=>getFrame(study,'ring',id,.18));assert.deepEqual(pair.map(visibleMode),[5,3]);
assert.ok(actualLoads(study,'ring',ringPair({scenario:'step'})).includes(.015));
for(const ids of Object.values(EAR_PRESETS))for(const id of ids)assert.ok(study.ear.has(id));
for(const ids of [['v1/narrow','v1/broad-refined'],['v1/broad-refined','v1/narrow']]){
  const pair=ids.map(id=>getFrame(study,'ear',id,.4)),angles=materialAngleUnion(pair,Math.PI);
  assert.equal(angles.length,89);
  for(const f of pair)for(const id of f.outer){const theta=f.materialAngles[id];assert.ok(angles.some(a=>Math.abs(a-theta)<1e-12));assert.equal(pointAt(f,theta).id,id);}
  for(const theta of angles)for(const f of pair){const p=pointAt(f,theta),best=Math.min(...Array.from(f.outer,id=>Math.abs(f.materialAngles[id]-theta)));assert.ok(Math.abs(p.theta-theta)<=best+1e-12);}
}
assert.equal(study.ring.index.cells.length,63);assert.equal(study.ear.size,20);
assert.equal(count,431);assert.equal(invalid,10);assert.equal(restarts,26);assert.ok(maxFloatError<1e-6);
let edgeCount=0,edgeUnknown=0;
for(const run of study.edge.index.runs){
  for(const s of run.frames){
    check('edge',run.id,s.load);edgeCount++;if(!s.usable_equilibrium)edgeUnknown++;
    const f=getFrame(study,'edge',run.id,s.load);let area0=0,target=0;
    for(let j=0;j<f.faces.length;j+=3){
      const [a,b,c]=f.faces.slice(j,j+3),x=f.X;
      const area=Math.abs((x[2*b]-x[2*a])*(x[2*c+1]-x[2*a+1])-(x[2*b+1]-x[2*a+1])*(x[2*c]-x[2*a]))/2;
      area0+=area;target+=area*f.lambda[j/3]**2;
    }
    assert.ok(Math.abs(target-s.target_area)<1e-12,'Rendered edge growth field must reproduce archived target area');
    assert.ok(Math.abs(target/area0-1-s.area_excess)<1e-12,'Do not substitute q for actual g');
  }
  for(const [file,hash]of Object.entries(run.archive_sha256))assert.equal(createHash('sha256').update(await readFile(new URL(`../experiments/edge/data/v1/${run.archive}/${file}`,base))).digest('hex'),hash);
}
assert.equal(edgeCount,82);assert.equal(edgeUnknown,19);
for(const pair of Object.values(EDGE_PRESETS))for(const id of pair)assert.ok(study.edge.index.runs.some(r=>r.id===id));
const mixed=getFrame(study,'edge','area-p16-b10',.06);assert.equal(visibleMode(mixed),9);assert.ok(mixed.status.peak_power_fraction<.25);
for(const [id,c]of study.stability){
  const source=getFrame(study,'ring',id,c.source.g);
  for(const [file,sha]of Object.entries(c.source.files))assert.equal(source.run.archive_sha256[file],sha,'Stability identity must bind the exact source archive');
  assert.equal(stabilityCase(study,source),c);
  assert.equal(stabilityCase(study,{...source,fi:source.fi+1}),null);
  assert.equal(stabilityCase(study,{...source,g:.15}),null);
  assert.equal(stabilityCase(study,{...source,kind:'edge'}),null);
  for(const stage of ['source','final']){
    const f=stabilityFrame(study,id,stage);assert.equal(f.stabilityStage,stage);assert.equal(f.id,`${id}/${stage}`);
    assert.equal(stabilityCase(study,f),null,'A derived surface cannot inherit the source-frame label');
    if(stage==='source')assert.deepEqual(f.positions,source.positions);
    else assert.notDeepEqual(f.positions,source.positions,'Final coordinates must be actually replaced');
    const vertices=surfaceVertices(f);f.faces.forEach((v,j)=>{for(let k=0;k<3;k++)assert.equal(vertices[j*7+k],f.positions[v*3+k]);});
    const d=c[stage==='source'?'source_diagnostic':'final_diagnostic'];
    assert.equal(f.gradient,d.free_gradient_inf);assert.equal(f.totalEnergy,d.energy);assert.equal(f.status.free_gradient_inf,d.free_gradient_inf);assert.equal(f.status.stability,d.curvature_status);assert.equal(f.energy,null,'Do not inherit source energy components into a corrected frame');
  }
}
assert.equal(study.stability.size,4);
const sources=['evidence.mjs','../experiments/edge/browser.mjs','../experiments/edge/data/v1/index.json','../experiments/edge/data/v1/geometry.bin','../experiments/stability/data/v1/display.json','../experiments/stability/data/v1/surfaces.bin',...[...study.stability.keys()].map(id=>`../experiments/stability/data/v1/${id}.json`),'model.mjs' ,'render.mjs','check-data.mjs','../experiments/ring/browser.mjs','../experiments/ring/data/v1/map.json','../experiments/ring/data/v1/geometry.bin',...[...study.ear.keys()].map(id=>`../experiments/ear/data/${id}/trajectory.json`),'../experiments/attachment/data/study.json','../experiments/attachment/comparison.json',...[...study.attachment.keys()].map(id=>`../experiments/attachment/data/${id}/trajectory.json`)];
const sourceSHA256=Object.fromEntries(await Promise.all(sources.map(async path=>[`web/${path}`,createHash('sha256').update(await readFile(new URL(path,base))).digest('hex')])));
console.log(JSON.stringify({result:'passed',testedAt:new Date().toISOString(),sourceSHA256,frames:count+8,edgeFrames:edgeCount,edgeUnknown,stabilitySurfaces:8,earHistories:study.ear.size,attachmentHistories:study.attachment.size,invalidFrames:invalid,restartFrames:restarts,mapCells:63,max_rms_error:maxRMS,max_power_error:maxPower,max_gpu_float_error:maxFloatError},null,2));
