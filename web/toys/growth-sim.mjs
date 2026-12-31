import {clamp, sub, dot, cross, norm, key, random, hashPairs} from './math.mjs';

export const PRESETS = {
  disk: {name:'裙边圆盘 · Ruffled disk', interior:.08, margin:1.8, width:.20, bend:1.8, cup:0},
  sparassis: {name:'绣球菌 · Sparassis', interior:.25, margin:2.5, width:.42, bend:1.5, cup:.18},
  ear: {name:'碗状木耳 · Wood-ear', interior:.12, margin:1.4, width:.35, bend:4.5, cup:1.25},
};
const distance=(a,b)=>norm(sub(a,b));
const quality=(p,t)=>{
  const [a,b,c]=t.map(i=>p[i]);
  return norm(cross(sub(b,a),sub(c,a)))/(distance(a,b)**2+distance(b,c)**2+distance(c,a)**2);
};

// Dimensionless spring membrane + dihedral elastic sheet, not a continuum solver.
export class GrowthSim {
  constructor({preset='disk',seed=42,collision=true,maxTriangles=3600}={}) {
    if(!PRESETS[preset]) throw new RangeError('Unknown growth preset');
    this.preset=preset;this.params=PRESETS[preset];this.seed=seed;this.collision=collision;
    this.maxTriangles=maxTriangles;this.steps=0;this.splits=0;this.flips=0;this.contacts=0;
    this.vertices=[];this.triangles=[];
    const rng=random(seed), h=.105, ids=new Map();
    for(let j=-12;j<=12;j++) for(let i=-16;i<=16;i++) {
      const x=(i+j*.5)*h, y=j*h*Math.sqrt(3)/2, r=Math.hypot(x,y);
      if(r>1)continue;
      ids.set(`${i},${j}`,this.vertices.length);
      this.vertices.push({p:[x,y,(rng()-.5)*.004],v:[0,0,0],uv:[x,y],paint:0,fixed:r<.12});
    }
    for(let j=-12;j<=12;j++) for(let i=-16;i<=16;i++) {
      const a=ids.get(`${i},${j}`),b=ids.get(`${i+1},${j}`),c=ids.get(`${i},${j+1}`),d=ids.get(`${i+1},${j+1}`);
      if([a,b,c].every(x=>x!==undefined))this.triangles.push([a,b,c]);
      if([b,d,c].every(x=>x!==undefined))this.triangles.push([b,d,c]);
    }
    this.rebuild();
    // Start with a circular material rim instead of a clipped lattice staircase.
    for(let i=0;i<this.vertices.length;i++)if(this.rim[i].length===2){const v=this.vertices[i],r=Math.hypot(...v.uv);for(let k=0;k<2;k++){v.uv[k]/=r;v.p[k]=v.uv[k];}}
    this.rebuild();
  }
  rebuild(rest=new Map()) {
    this.edges=new Map();this.neighbors=this.vertices.map(()=>new Set());
    this.triangles.forEach((t,ti)=>t.forEach((a,k)=>{
      const b=t[(k+1)%3],c=t[(k+2)%3],id=key(a,b);
      if(!this.edges.has(id))this.edges.set(id,{a,b,rest:rest.get(id)??distance(this.vertices[a].p,this.vertices[b].p),faces:[],opp:[]});
      const e=this.edges.get(id);e.faces.push(ti);e.opp.push(c);
      this.neighbors[a].add(b);this.neighbors[b].add(a);
    }));
    // Exclude two topological rings: repulsion acts on nonlocal material only.
    this.rim=this.vertices.map(()=>[]);
    for(const e of this.edges.values())if(e.faces.length===1){this.rim[e.a].push(e.b);this.rim[e.b].push(e.a);}
    this.excluded=this.neighbors.map((ns,i)=>{const s=new Set([i,...ns]);for(const j of ns)for(const k of this.neighbors[j])s.add(k);return s;});
  }
  field(v) {
    const p=this.params,r=Math.hypot(...v.uv);
    return (p.interior+p.margin*Math.exp(-(1-r)/p.width))*clamp(r/.2,0,1)+v.paint;
  }
  paintAt(point,radius=.22,amount=.3) {
    let n=0;for(const v of this.vertices){const d=distance(v.p,point);if(d<radius){v.paint=clamp(v.paint+amount*(1-d/radius),0,4);n++;}}return n;
  }
  step(count=1) {
    for(let iter=0;iter<count;iter++)this.substep();
  }
  substep() {
    const vs=this.vertices, f=vs.map(()=>[0,0,0]), dt=.025, p=this.params;
    const growing=this.steps<2400 && this.triangles.length<this.maxTriangles-64;
    for(const e of this.edges.values()) {
      const a=vs[e.a],b=vs[e.b],v=sub(b.p,a.p),l=norm(v);
      if(growing)e.rest*=1+.00065*.5*(this.field(a)+this.field(b));
      const coeff=18*(l-e.rest)/Math.max(l,1e-10);
      for(let k=0;k<3;k++){const force=coeff*v[k];f[e.a][k]+=force;f[e.b][k]-=force;}
      if(e.opp.length!==2)continue;
      const [ci,di]=e.opp,c=vs[ci].p,d=vs[di].p;
      const N1=cross(v,sub(c,a.p)),N2=cross(sub(d,a.p),v),n1=norm(N1),n2=norm(N2);
      if(Math.min(n1,n2)<1e-9)continue;
      const u=N1.map(x=>x/n1),w=N2.map(x=>x/n2),edir=v.map(x=>x/l);
      const theta=Math.atan2(dot(cross(w,u),edir),clamp(dot(u,w),-1,1));
      const natural=p.cup*(n1+n2)/(3*l);
      const coeffB=-2*p.bend*.105**2*l*l/(.5*(n1+n2))*clamp(theta-natural,-2.2,2.2);
      const gc=u.map(x=>x*l/n1),gd=w.map(x=>x*l/n2);
      const uc=dot(sub(c,a.p),v)/(l*l),ud=dot(sub(d,a.p),v)/(l*l);
      for(let k=0;k<3;k++) {
        f[e.a][k]+=coeffB*(-(1-uc)*gc[k]-(1-ud)*gd[k]);
        f[e.b][k]+=coeffB*(-uc*gc[k]-ud*gd[k]);f[ci][k]+=coeffB*gc[k];f[di][k]+=coeffB*gd[k];
      }
    }
    // Mild curve tension fairs the free rim, as in the reference prototype.
    for(let i=0;i<vs.length;i++)if(this.rim[i].length===2){const [a,b]=this.rim[i];for(let k=0;k<3;k++)f[i][k]+=.5*((vs[a].p[k]+vs[b].p[k])*.5-vs[i].p[k]);}
    this.contacts=0;
    if(this.collision)hashPairs(vs.map(v=>v.p),.14,(i,j)=>{
      if(this.excluded[i].has(j))return;
      const d=sub(vs[i].p,vs[j].p),l=norm(d);if(l>=.14||l<1e-9)return;
      this.contacts++;const c=16*(.14-l)/l;
      for(let k=0;k<3;k++){f[i][k]+=c*d[k];f[j][k]-=c*d[k];}
    });
    for(let i=0;i<vs.length;i++) {
      const v=vs[i];if(v.fixed)continue;
      for(let k=0;k<3;k++){v.v[k]=.86*v.v[k]+dt*f[i][k];v.p[k]+=clamp(dt*v.v[k],-.008,.008);}
    }
    this.steps++;
    if(this.steps%16===0 && growing)this.remesh();
  }
  remesh() {
    const rest=new Map([...this.edges].map(([k,e])=>[k,e.rest]));
    const occupied=new Set(), splits=[];
    // Longest first prevents continually growing rim edges from starving behind small edges.
    const candidates=[...this.edges.values()].map(e=>({e,length:Math.max(e.rest,distance(this.vertices[e.a].p,this.vertices[e.b].p))})).sort((a,b)=>b.length-a.length);
    for(const {e,length} of candidates) {
      if(length<.148)break;
      if(splits.length>=32 || this.triangles.length+2*splits.length>=this.maxTriangles-2)break;
      if(e.faces.some(t=>occupied.has(t)))continue;
      e.faces.forEach(t=>occupied.add(t));splits.push(e);
    }
    const replacements=new Map();
    for(const e of splits) {
      const a=this.vertices[e.a],b=this.vertices[e.b],mid=this.vertices.length;
      this.vertices.push({p:a.p.map((x,k)=>(x+b.p[k])/2),v:a.v.map((x,k)=>(x+b.v[k])/2),uv:a.uv.map((x,k)=>(x+b.uv[k])/2),paint:(a.paint+b.paint)/2,fixed:a.fixed&&b.fixed});
      rest.set(key(e.a,mid),e.rest/2);rest.set(key(e.b,mid),e.rest/2);
      for(const ti of e.faces) {
        const t=this.triangles[ti];let k=0;while(key(t[k],t[(k+1)%3])!==key(e.a,e.b))k++;
        const [a,b,c]=[t[k],t[(k+1)%3],t[(k+2)%3]];
        const ac=rest.get(key(a,c)),bc=rest.get(key(b,c));
        rest.set(key(mid,c),.5*Math.sqrt(Math.max(1e-10,2*ac*ac+2*bc*bc-e.rest*e.rest)));
        replacements.set(ti,[[a,mid,c],[mid,b,c]]);
      }
      this.splits++;
    }
    if(splits.length){this.triangles=this.triangles.flatMap((t,i)=>replacements.get(i)||[t]);this.rebuild(rest);}
    // Intrinsic-length-preserving flips improve worst triangle quality, never reset stress.
    const points=this.vertices.map(v=>v.p), used=new Set();let changed=false;
    for(const e of this.edges.values()) {
      if(e.faces.length!==2||e.faces.some(t=>used.has(t)))continue;
      const [c,d]=e.opp,a=e.a,b=e.b;
      if(this.edges.has(key(c,d)))continue;
      const t0=[c,d,b],t1=[d,c,a],old0=this.triangles[e.faces[0]],old1=this.triangles[e.faces[1]];
      if(Math.min(quality(points,t0),quality(points,t1))<1.15*Math.min(quality(points,old0),quality(points,old1)))continue;
      const oldN=cross(sub(points[b],points[a]),sub(points[c],points[a]));
      if(dot(oldN,cross(sub(points[d],points[c]),sub(points[b],points[c])))<=0 || dot(oldN,cross(sub(points[c],points[d]),sub(points[a],points[d])))<=0)continue;
      const L=e.rest,ac=rest.get(key(a,c)),bc=rest.get(key(b,c)),ad=rest.get(key(a,d)),bd=rest.get(key(b,d));
      const x=(ac*ac+L*L-bc*bc)/(2*L),y=(ad*ad+L*L-bd*bd)/(2*L);
      if(x<=0||x>=L||y<=0||y>=L)continue;
      const hc=Math.sqrt(Math.max(0,ac*ac-x*x)),hd=Math.sqrt(Math.max(0,ad*ad-y*y));
      rest.set(key(c,d),Math.hypot(x-y,hc+hd));
      this.triangles[e.faces[0]]=t0;this.triangles[e.faces[1]]=t1;e.faces.forEach(t=>used.add(t));this.flips++;changed=true;
    }
    if(changed)this.rebuild(rest);
  }
  stats() {
    const z=this.vertices.map(v=>v.p[2]),mean=z.reduce((s,x)=>s+x,0)/z.length;
    return {vertices:z.length,triangles:this.triangles.length,steps:this.steps,splits:this.splits,flips:this.flips,contacts:this.contacts,heightVariance:z.reduce((s,x)=>s+(x-mean)**2,0)/z.length,growing:this.steps<2400&&this.triangles.length<this.maxTriangles-64};
  }
}
