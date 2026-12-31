/** Target operations depend only on scene metadata, never displayed frames or I/O. */
import {EAR_PRESETS,EDGE_PRESETS,ATTACHMENT_LOADS,ringPair,attachmentID,closestLoad,actualLoads,materialAngleUnion,getFrame} from './model.mjs';
export const PRESENTATION=['point','az','el','zoom','input','growth','boundary'];
export const isExperiment=s=>['ring','edge','ear','attachment'].includes(s.view);
export function sceneIDs(study,s){
  if(s.view==='edge')return EDGE_PRESETS[s.scenario];
  if(s.view==='ring'&&s.scenario==='stability')return [s.stabilityID,s.stabilityID];
  if(s.view==='attachment')return ['F05-G05',`F${s.fixedRange}-G${s.growthRegion}`].map(base=>attachmentID(study,base,s));
  if(s.view==='ear')return s.scenario==='custom'?[s.earA,s.earB]:EAR_PRESETS[s.scenario]||EAR_PRESETS.area;
  return ringPair(s);
}
export function targetLoads(study,s){
  if(!isExperiment(s))return [];
  if(s.view==='ring'&&s.scenario==='stability')return [.18];
  if(s.view==='attachment')return ATTACHMENT_LOADS;
  if(s.view==='ear')return [...new Set(sceneIDs(study,s).flatMap(id=>study.earCatalog.get(id)?.frames.map(f=>f.area_excess)||[]))].sort((a,b)=>a-b);
  return actualLoads(study,s.view,sceneIDs(study,s));
}
export function normalizeTarget(study,value){
  const s={...value};
  for(const k of ['g','point','az','el','zoom'])if(!Number.isFinite(s[k]))throw new TypeError(`Non-finite target ${k}`);
  if(s.view==='ear'){
    s.beta=.0002;
    for(const [i,k]of ['earA','earB'].entries())if(!study.earCatalog.has(s[k]))s[k]=EAR_PRESETS.area[i];
  }
  if(s.view==='attachment'){s.scenario='factorial';s.beta=.0002;if(s.diagonal==='backward')s.control='primary';}
  if(s.view==='ring'){
    if(s.scenario==='step')s.beta=.0002;
    if(s.scenario==='stability')s.beta=study.ring.index.runs.find(r=>r.id===s.stabilityID).beta;
    if(s.scenario==='flat'&&![.00005,.0002,.0008].includes(s.beta))s.beta=.0008;
  }
  const loads=targetLoads(study,s);if(loads.length)s.g=closestLoad(loads,s.g);
  s.point=Math.max(0,Math.min(1,s.point));s.zoom=Math.max(.65,Math.min(1.7,s.zoom));s.el=Math.max(-1.4,Math.min(1.4,s.el));
  return Object.freeze(s);
}
export function moveTarget(study,s,step){const loads=targetLoads(study,s);return normalizeTarget(study,{...s,g:loads[Math.max(0,Math.min(loads.length-1,loads.indexOf(s.g)+step))]});}
export function targetAngles(study,s){
  if(!isExperiment(s))return [];
  if(['ear','attachment'].includes(s.view)){
    const catalog=s.view==='ear'?study.earCatalog:study.attachmentCatalog;
    const angles=[0,Math.PI,...sceneIDs(study,s).flatMap(id=>{
      // The half-ellipse contract samples n+1 material angles; no coordinates are synthesized.
      const entry=catalog.get(id),n=entry?.config.n;if(!n||!entry.frames.some(f=>Math.abs(f.area_excess-s.g)<1e-10))return [];
      return Array.from({length:n+1},(_,i)=>i*Math.PI/n);
    })].sort((a,b)=>a-b);
    return angles.filter((a,i)=>i===0||a-angles[i-1]>1e-12);
  }
  return materialAngleUnion(sceneIDs(study,s).map(id=>getFrame(study,s.view,id,s.g)),2*Math.PI);
}
