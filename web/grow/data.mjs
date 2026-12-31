import {loads,modern} from './growth.mjs';
const root=new URL('./data/',import.meta.url);
export function require(ok,message){if(!ok)throw Error(message);}
export async function sha(bytes){return [...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(v=>v.toString(16).padStart(2,'0')).join('');}
export class Library{
  constructor(){this.cache=new Map();}
  reset(){this.cache.clear();this.idx=null;}
  async fetch(name,ref){
    require(/^[\w.-]+$/.test(name),'无效数据路径');
    const key=name+':'+(ref?.sha256||'');if(this.cache.has(key))return this.cache.get(key);
    const promise=(async()=>{const r=await fetch(new URL(name,root));require(r.ok,`读取失败（${r.status}），请重试`);const b=await r.arrayBuffer();if(ref)require(b.byteLength===ref.bytes&&await sha(b)===ref.sha256,'数据包校验失败，未展示该形态');return b;})();
    this.cache.set(key,promise);try{return await promise;}catch(e){this.cache.delete(key);throw e;}
  }
  async json(ref){return JSON.parse(new TextDecoder().decode(await this.fetch(ref.file,ref)));}
  async index(){if(!this.idx){const b=await this.fetch('index.json');const v=JSON.parse(new TextDecoder().decode(b));require(v.schema==='folds.grow/1'&&v.lambdaMax>1,'数据索引不匹配');this.idx=v;}return this.idx;}
  async hull(key){const index=await this.index(),ref=index.hulls[key];require(ref,'缺少共同轮廓');const points=new Float64Array(await this.fetch(ref.file,ref));require(points.length>=9&&points.length%3===0&&[...points].every(Number.isFinite),'共同轮廓数据不合格');return points;}
  async frame(scene,which,step){
    const index=await this.index(),ref=index.cases[scene+'/'+which];require(ref,'没有这个条件');const meta=await this.json(ref);
    require(meta.schema==='folds.grow.case/1'&&meta.scene===scene&&meta.case===which,'条件身份不匹配');
    const rec=meta.frames.find(f=>f.value===step);if(!rec)return {missing:true,scene,case:which,value:step,reason:'未计算这个载荷'};
    require(rec.scene===scene&&rec.case===which&&rec.frame===(scene==='coil'?step:loads[scene].indexOf(step)),'帧身份不匹配');
    if(!rec.qualified){require(rec.payload===null,'不合格帧含有几何');return {missing:true,scene,case:which,value:step,reason:rec.exit};}
    require(rec.stability==='not_assessed'&&rec.force>=0&&rec.force<=(scene==='coil'?2e-7:scene==='frond'?2e-8:1e-7),'帧资格不合格');
    require(scene==='overfold'?rec.certificate.status==='certified_path_from_flat'&&rec.certificate.replay==='verified'&&rec.certificate.active===0:scene==='coil'?rec.certificate.status==='certified_no_intersection':rec.geometry.status==='certified_no_intersection','几何资格不合格');
    require(scene!=='frond'||[0,.04,.06,.09].includes(step),'超出扇叶展示边界');
    if(scene==='fork')require(rec.shallow.tilt<=85&&rec.shallow.adjacent<=45,'圆环静态展示筛选未通过');
    if(modern(scene))require(loads[scene].includes(step),'超出实际加载帧');
    const [mesh,bytes]=await Promise.all([this.json(meta.mesh),this.fetch(rec.payload.file,rec.payload)]);
    require(mesh.scene===scene&&mesh.case===which,'材料身份不匹配');
    const V=mesh.X.length,T=mesh.F.length,raw=new Float64Array(bytes);
    require(bytes.byteLength===8*(3*V+T)&&[...raw].every(Number.isFinite),'坐标尺寸或数值不匹配');
    require(mesh.F.every(f=>f.length===3&&f.every(i=>Number.isInteger(i)&&i>=0&&i<V)),'连边不匹配');
    require(mesh.fixed.length>0&&mesh.fixed.every(i=>Number.isInteger(i)&&i>=0&&i<V),'固定位置不匹配');
    const positions=raw.slice(0,3*V),flat=Float64Array.from(mesh.X.flatMap(p=>[...p,0]));
    require(flat.length===positions.length&&[...flat].every(Number.isFinite),'材料坐标不匹配');
    require(mesh.fixed.every(i=>[0,1,2].every(k=>positions[3*i+k]===flat[3*i+k])),'固定点移动');
    return {positions,flat,faces:Uint32Array.from(mesh.F.flat()),fixed:mesh.fixed,lambda:raw.slice(3*V),rec,config:meta.config,sources:meta.sources,mesh};
  }
}
