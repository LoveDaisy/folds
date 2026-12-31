/** Independent audit of the metadata that defines target operations. Node 22+. */
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {createStudy,loadStudy,loadMetadata,loadScene,actualLoads,materialAngleUnion,getFrame,EAR_PRESETS,BETAS} from './model.mjs';
import {normalizeTarget,targetLoads,sceneIDs,targetAngles,moveTarget} from './target.mjs';
const base=new URL('./',import.meta.url);globalThis.location={href:base.href};
const requests=[];
globalThis.fetch=async value=>{const url=new URL(value,base);assert.equal(url.protocol,'file:');requests.push(url.href);try{return new Response(await readFile(url));}catch{return new Response('',{status:404});}};
const metadata=createStudy();for(const view of ['ring','ear','attachment','edge'])await loadMetadata(metadata,{view});
assert.equal(metadata.ear.size,0);assert.equal(metadata.attachment.size,0);assert.equal(metadata.stability.size,0);
assert.equal(requests.filter(v=>v.endsWith('trajectory.json')).length,0);
const full=await loadStudy();
let timelines=0,angles=0;
const defaults={view:'ring',scenario:'seeds',beta:.00005,seed:19,g:.18,point:0,az:0,el:.7,zoom:1,diagonal:'alternating',control:'primary',source:'selected',fixedRange:'05',growthRegion:'10'};
for(const [id,c]of metadata.earCatalog){assert.deepEqual(c.frames,full.ear.get(id).frames,`Catalog vs trajectory ${id}`);}
const check=value=>{
  const target=normalizeTarget(metadata,{...defaults,...value}),ids=sceneIDs(metadata,target);
  const expected=target.view==='attachment'?[0,.05,.1,.2,.3,.4]:actualLoads(full,target.view,ids);
  assert.deepEqual(targetLoads(metadata,target),expected);timelines++;
  const frames=ids.map(id=>getFrame(full,target.view,id,target.g));
  const actual=materialAngleUnion(frames,['ring','edge'].includes(target.view)?2*Math.PI:Math.PI),domain=targetAngles(metadata,target);
  assert.equal(domain.length,actual.length,`Angles for ${JSON.stringify(value)}`);
  actual.forEach((v,i)=>assert.ok(Math.abs(v-domain[i])<1e-12));angles++;
};
for(const scenario of ['seeds','step','flat'])for(const beta of BETAS)for(const seed of [7,19,41])check({scenario,beta,seed});
for(const a of metadata.earCatalog.keys())for(const b of metadata.earCatalog.keys())check({view:'ear',scenario:'custom',earA:a,earB:b,g:.4});
for(const scenario of Object.keys(EAR_PRESETS))for(const g of [0,.05,.1,.2,.3,.4])check({view:'ear',scenario,g});
for(const diagonal of ['alternating','backward'])for(const control of ['primary','seed43','mirror'])for(const source of ['selected','original'])for(const g of [0,.05,.1,.2,.3,.4])check({view:'attachment',diagonal,control,source,g});
const step=normalizeTarget(metadata,{...defaults,scenario:'step'});assert.equal(moveTarget(metadata,step,1).g,.195);
const seeds=normalizeTarget(metadata,defaults);assert.equal(moveTarget(metadata,seeds,1).g,.24);
// Frozen target is accepted unchanged by the resource layer, including custom fallback.
const custom=normalizeTarget(metadata,{...defaults,view:'ear',scenario:'custom',earA:'invalid',earB:'v1/broad-refined',g:.4});
const before=JSON.stringify(custom);await loadScene(metadata,custom);assert.equal(JSON.stringify(custom),before);
console.log(JSON.stringify({result:'passed',catalogHistories:metadata.earCatalog.size,timelines,angles,metadataTrajectoryRequests:0},null,2));
