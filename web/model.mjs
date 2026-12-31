import {loadRingMap, frameData, materialRim} from '../experiments/ring/browser.mjs';
import {loadEdge, frameData as edgeFrameData} from '../experiments/edge/browser.mjs';

export const EDGE_BASE='../experiments/edge/data/v1/';
export const STABILITY_BASE='../experiments/stability/data/v1/';
export const EDGE_PRESETS={
  concentration:['area-p3','area-p16'],
  moderate:['area-p3','area-p8'],
  bending:['area-p3','area-p3-b10'],
  mixed:['area-p3-b10','area-p16-b10'],
  seed:['area-p16-b10','low-seed19'],
  amplitude:['area-p16-b10','low-smallperturb'],
  mesh:['low-smallperturb','low-refined'],
  step:['area-p16-b10','low-halfstep'],
  unknown:['area-p16','p16-halfstep'],
  nominal:['area-p16','p16-halfperturb'],
  fixedg:['g-p3','g-p16'],
};

export const RING_BASE = '../experiments/ring/data/v1/';
export const ATTACHMENT_BASE = '../experiments/attachment/data/';
export const ATTACHMENT_CASES = ['F05-G05','F05-G10','F10-G05','F10-G10'];
export const ATTACHMENT_LOADS = [0,.05,.1,.2,.3,.4];
export const EAR_BASE = '../experiments/ear/data/';
export const BETAS = [.00002,.00005,.0001,.0002,.0004,.0008,.0016];
export const GROWTH = [0,.03,.06,.09,.12,.15,.18,.24,.30];
export const EAR_PRESETS = {
  area: ['v1/narrow','v1/broad'],
  attachment: ['v1/narrow','continuations-v1/narrow-wide-base'],
  mirror: ['continuations-v1/narrow-wide-base','intervention-continuations-v1/narrow-wide-base-mirror'],
  repeat: ['continuations-v1/narrow-wide-base','intervention-v1/narrow-wide-base-seed43'],
  failure: ['v1/narrow-wide-base','continuations-v1/narrow-wide-base'],
  refined: ['v1/narrow','continuations-v1/narrow-refined'],
};
export async function readJSON(url) {
  const r=await fetch(url); if(!r.ok) throw Error(`本地文件读取失败：${url} (${r.status})`); return r.json();
}
// Published identities also populate the selector before individual diagnostics are read.
export const STABILITY_IDS=['map-b200u-s7','sensitivity-halfstep','map-b50u-s7','map-b50u-s19'];

export function createStudy() {
  return {ear:new Map(),earCatalog:new Map(),attachment:new Map(),attachmentCatalog:new Map(),stability:new Map(),pending:new Map()};
}
// Cache successful reads and in-flight reads only. A rejected read must be retryable.
function once(study,key,read) {
  if(!study.pending.has(key)){
    const promise=Promise.resolve().then(read).catch(error=>{study.pending.delete(key);throw error;});
    study.pending.set(key,promise);
  }
  return study.pending.get(key);
}
async function catalog(study,kind) {
  return once(study,kind+'-catalog',async()=>{
    const base=kind==='ear'?EAR_BASE:ATTACHMENT_BASE, description=await readJSON(base+'study.json');
    const entries=await Promise.all(description.matrices.map(async matrix=>{
      const index=await readJSON(base+matrix.directory+'/index.json');
      return index.cases.map(c=>[matrix.directory+'/'+c.case,c]);
    }));
    const result=new Map(entries.flat());
    study[kind+'Catalog']=result;
    return result;
  });
}
async function trajectory(study,kind,id) {
  if(study[kind].has(id))return;
  return once(study,kind+'/'+id,async()=>{
    const t=await readJSON((kind==='ear'?EAR_BASE:ATTACHMENT_BASE)+id+'/trajectory.json');
    const p=t.provenance;
    if(p?.source_case&&!p.source_record)await trajectory(study,kind,p.source_matrix+'/'+p.source_case);
    study[kind].set(id,t);
  });
}
async function ring(study){return once(study,'ring',async()=>{study.ring=await loadRingMap(RING_BASE);});}
async function stability(study,ids,surfaces=false){
  await Promise.all(ids.map(id=>once(study,'stability/'+id,async()=>{study.stability.set(id,await readJSON(STABILITY_BASE+id+'.json'));})));
  if(surfaces)await once(study,'stability-surfaces',async()=>{
    const [display,buffer]=await Promise.all([readJSON(STABILITY_BASE+'display.json'),fetch(STABILITY_BASE+'surfaces.bin').then(r=>{if(!r.ok)throw Error('稳定性坐标读取失败');return r.arrayBuffer();})]);
    study.stabilityDisplay=display;study.stabilityBuffer=buffer;
  });
}
// Metadata is the operation domain. Trajectories/diagnostics cannot change it.
export async function loadMetadata(study,state) {
  if(['ring','map'].includes(state.view))await ring(study);
  if(state.view==='edge')await once(study,'edge',async()=>{study.edge=await loadEdge(EDGE_BASE);});
  if(state.view==='ear')await catalog(study,'ear');
  if(state.view==='attachment')await Promise.all([catalog(study,'attachment'),once(study,'attachment-comparison',async()=>{study.attachmentComparison=await readJSON(ATTACHMENT_BASE+'../comparison.json');})]);
}
// Each dependency is derived from the visible comparison, including its provenance
// and the matched alternating control needed for the backward finding.
export async function loadScene(study,state) {
  if(['about','nature'].includes(state.view))return;
  if(['ring','map'].includes(state.view)){
    await ring(study);
    if(state.view==='ring'){
      if(state.scenario==='stability')await stability(study,[state.stabilityID],true);
      else {
        const g=closestLoad(actualLoads(study,'ring',ringPair(state)),state.g);
        const ids=ringPair(state).filter(id=>STABILITY_IDS.includes(id)&&Math.abs(g-.18)<1e-12);
        await stability(study,[...new Set(ids)]);
      }
    }
    return;
  }
  if(state.view==='edge')return once(study,'edge',async()=>{study.edge=await loadEdge(EDGE_BASE);});
  if(state.view==='ear'){
    await catalog(study,'ear');
    const ids=state.scenario==='custom'?[state.earA,state.earB]:EAR_PRESETS[state.scenario]||EAR_PRESETS.area;
    await Promise.all(ids.map(id=>trajectory(study,'ear',id)));return;
  }
  if(state.view==='attachment'){
    await once(study,'attachment-comparison',async()=>{study.attachmentComparison=await readJSON(ATTACHMENT_BASE+'../comparison.json');});
    const variants=state.diagonal==='backward'?[state,{...state,diagonal:'alternating',control:'primary'}]:[state];
    const ids=[...new Set(variants.flatMap(s=>ATTACHMENT_CASES.map(base=>attachmentID(study,base,s))))];
    await Promise.all(ids.map(id=>trajectory(study,'attachment',id)));
  }
}
// Explicit full-evidence audit entry point. The application uses loadScene instead.
export async function loadStudy() {
  const study=createStudy();
  // Audit every archive, without starting all families and histories together.
  // This path has no user-facing latency requirement; keep its request burst bounded.
  await ring(study);
  for(const kind of ['ear','attachment']){
    const ids=[...(await catalog(study,kind)).keys()];
    for(let i=0;i<ids.length;i+=4)await Promise.all(ids.slice(i,i+4).map(id=>trajectory(study,kind,id)));
  }
  await loadScene(study,{view:'edge'});
  await stability(study,STABILITY_IDS,true);
  await once(study,'attachment-comparison',async()=>{study.attachmentComparison=await readJSON(ATTACHMENT_BASE+'../comparison.json');});
  return study;
}
export function ringID(beta,seed=7,group='map') {return `${group}-b${Math.round(beta*1e6)}u-s${seed}`;}
export function ringPair(state) {
  if(state.scenario==='step') return [ringID(.0002), 'sensitivity-halfstep'];
  if(state.scenario==='flat') return [ringID(state.beta,7,'legacy'),ringID(state.beta)];
  return [ringID(state.beta),ringID(state.beta,state.seed)];
}
export function frameLoads(study,kind,id) {
  if(kind==='edge')return study.edge.index.runs.find(r=>r.id===id)?.frames.map(f=>f.load)||[];
  const frames=kind!=='ring'?(kind==='attachment'?study.attachment:study.ear).get(id)?.frames:study.ring.index.runs.find(r=>r.id===id)?.frames;
  return frames?.map(f=>kind!=='ring'?f.area_excess:f.g)||[];
}
export function actualLoads(study,kind,ids) {
  return [...new Set(ids.flatMap(id=>frameLoads(study,kind,id)))].sort((a,b)=>a-b);
}
export function closestLoad(loads,g) {return loads.reduce((a,b)=>Math.abs(b-g)<Math.abs(a-g)?b:a,loads[0]);}
export function rimValues(positions,outer) {
  const z=Array.from(outer,id=>positions[3*id+2]);
  const mean=z.reduce((a,b)=>a+b,0)/z.length;
  return {z,mean,rms:Math.sqrt(z.reduce((s,v)=>s+(v-mean)**2,0)/z.length)};
}
export function getFrame(study,kind,id,g) {
  if(kind==='edge'){
    const run=study.edge.index.runs.find(r=>r.id===id),fi=run?.frames.findIndex(f=>Math.abs(f.load-g)<1e-10);
    if(fi==null||fi<0)return null;
    const d=edgeFrameData(study.edge,id,fi),s=d.status,c=run.config;
    const lambda=[];
    for(let k=0;k<d.faces.length;k+=3){let x=0,y=0;for(let j=0;j<3;j++){const v=d.faces[k+j];x+=d.X[2*v]/3;y+=d.X[2*v+1]/3;}lambda.push(Math.exp(s.g*Math.min(1,Math.max(0,(Math.hypot(x,y)-c.mesh.r0)/(1-c.mesh.r0)))**c.p));}
    return {...d,kind,id,fi,g,rim:materialRim(d),lambda,valid:s.usable_equilibrium,force:s.force_converged,gradient:s.free_gradient_inf,geometry:s.geometry.status,success:s.scipy_success,stop:s.stop_reason,energy:[s.energy_stretch,s.energy_bend],beta:c.beta,seed:c.seed,config:c,archive:EDGE_BASE+run.archive+'/',fixedEdges:null,center:[0,0,0]};
  }
  if(kind==='ring') {
    const run=study.ring.index.runs.find(r=>r.id===id);
    const fi=run?.frames.findIndex(f=>Math.abs(f.g-g)<1e-10);
    if(fi==null||fi<0) return null;
    const data=frameData(study.ring,id,fi), rim=materialRim(data), s=data.status;
    const lambda=[];
    for(let k=0;k<data.faces.length;k+=3) {
      let x=0,y=0; for(let j=0;j<3;j++){const id=data.faces[k+j];x+=data.X[2*id]/3;y+=data.X[2*id+1]/3;}
      lambda.push(Math.exp(g*Math.min(1,Math.max(0,(Math.hypot(x,y)-.4)/.6))**3));
    }
    return {...data,kind,id,fi,g,rim,lambda,valid:s.usable_equilibrium,force:s.force_converged,
      gradient:s.free_gradient_inf,geometry:s.geometry,success:s.scipy_success,stop:s.stop_reason,
      energy:[s.energy_stretch,s.energy_bend],beta:run.beta,seed:run.seed,config:run.config,
      archive:`${RING_BASE}${run.archive}/`,fixedEdges:null,center:[0,0,0]};
  }
  const trajectory=(kind==='attachment'?study.attachment:study.ear).get(id), fi=trajectory?.frames.findIndex(f=>Math.abs(f.area_excess-g)<1e-10);
  if(fi==null||fi<0) return null;
  const t=trajectory,s=t.frames[fi],positions=Float64Array.from(t.P[fi].flat()), outer=Uint32Array.from(t.rim);
  return {kind,id,fi,g,positions,faces:Uint32Array.from(t.F.flat()),X:Float64Array.from(t.X.flat()),
    fixed:Uint32Array.from(t.fixed),outer,materialAngles:Float64Array.from(t.X.map(([x,y])=>Math.atan2(y/t.config.aspect,x))),
    rim:rimValues(positions,outer),lambda:t.face_lambda[fi],valid:s.display_valid,force:s.solver.force_converged,
    gradient:s.solver.free_gradient_inf,geometry:s.ear_geometry.status,success:s.solver.success,
    stop:s.solver.message,energy:[s.solver.energy_stretch,s.solver.energy_bend],beta:t.config.beta,
    seed:t.config.seed,config:t.config,status:s,provenance:t.provenance,archive:`${kind==='attachment'?ATTACHMENT_BASE:EAR_BASE}${id}/`,
    fixedEdges:t.fixed_edges,trajectory:t,center:[0,.42,0]};
}
export function pointAt(frame,theta) {
  let nearest=0,distance=Infinity;
  frame.outer.forEach((id,i)=>{let d=Math.abs(frame.materialAngles[id]-theta);if(['ring','edge'].includes(frame.kind))d=Math.min(d,Math.abs(2*Math.PI-d));if(d<distance){nearest=i;distance=d;}});
  const id=frame.outer[nearest];
  return {index:nearest,id,theta:frame.materialAngles[id],xyz:Array.from(frame.positions.slice(3*id,3*id+3))};
}
export function materialAngleUnion(frames,thetaMax) {
  const all=[0,thetaMax,...frames.filter(Boolean).flatMap(f=>Array.from(f.outer,id=>f.materialAngles[id]))].sort((a,b)=>a-b);
  // Merge only floating-point representations of the same material angle.
  return all.filter((v,i)=>i===0||v-all[i-1]>1e-12);
}
export function inputPositions(frame) {
  const p=new Float32Array(frame.X.length/2*3);
  for(let i=0;i<p.length/3;i++){p[3*i]=frame.X[2*i];p[3*i+1]=frame.X[2*i+1];}
  return p;
}
export function visibleMode(frame) {return ['ring','edge'].includes(frame?.kind) && frame.status.rim_rms>=.001 ? frame.status.visible_k:null;}

// Only the exact archived source identity may receive this local evidence.
export function stabilityCase(study,frame){
  if(frame?.kind!=='ring'||frame.stabilityStage)return null;
  const c=study.stability.get(frame.id);
  return c&&c.source.frame_index===frame.fi&&Math.abs(c.source.g-frame.g)<1e-12?c:null;
}
export function stabilityFrame(study,id,stage){
  const c=study.stability.get(id),f=getFrame(study,'ring',id,c.source.g);
  const diagnostic=c[stage==='source'?'source_diagnostic':'final_diagnostic'];
  const s=study.stabilityDisplay.surfaces.find(s=>s.id===`${id}/${stage}`);
  const positions=new Float32Array(study.stabilityBuffer,s.offset_bytes,s.vertices*3);
  // Display coordinates are archived float32; all numerical claims use the full precision diagnostic.
  return {...f,id:s.id,positions,rim:rimValues(positions,f.outer),stabilityStage:stage,stabilityID:id,
    diagnostic,totalEnergy:diagnostic.energy,gradient:diagnostic.free_gradient_inf,
    geometry:diagnostic.geometry.status,force:diagnostic.free_gradient_inf<=(stage==='source'?1e-7:2e-12),
    success:stage==='source'?f.success:null,stop:stage==='source'?f.stop:'同载荷松弛 / 驻点修正，详见诊断记录',
    // The diagnostic supplies total energy, not its stretch/bend split. Do not inherit the source split.
    energy:null,status:{...diagnostic.observation,free_gradient_inf:diagnostic.free_gradient_inf,geometry:diagnostic.geometry,stability:diagnostic.curvature_status},
    archive:STABILITY_BASE};
}

// Selection follows the archived same-load comparison; never borrow another load.
export function attachmentCase(base,state) {
  return base+(state.diagonal==='backward'?'-diagonal':state.control==='mirror'?'-mirror':state.control==='seed43'?'-seed43':'');
}
export function attachmentID(study,base,state) {
  const name=attachmentCase(base,state);
  const original=state.diagonal==='backward'?'diagonal-v1':state.control==='primary'?'v1':'controls-v1';
  if(state.source==='original')return `${original}/${name}`;
  const row=study.attachmentComparison.rows.find(r=>r.case===name&&Math.abs(r.area_excess-state.g)<1e-10);
  return row?.directory?`${row.directory}/${name}`:`${original}/${name}`;
}
export function availableSeeds(study,beta) {
  return (study.ring?.index.runs||[]).filter(r=>r.group==='map'&&r.beta===beta).map(r=>r.seed).sort((a,b)=>a-b);
}
export function nextSeed(study,beta,current) {
  const seeds=availableSeeds(study,beta).filter(s=>s!==7);
  return seeds.length?seeds[(seeds.indexOf(current)+1)%seeds.length]:current;
}
export function formatNumber(n,d=6) {
  if(n==null||!Number.isFinite(Number(n)))return '—';
  n=Number(n);if(n===0)return d?'0.'+'0'.repeat(d):'0';
  // Small saved values stay visible and keep their sign; only exact zero is zero.
  return Math.abs(n)<10**(-d)?n.toExponential(3):n.toFixed(d);
}
