import {clamp, random} from './math.mjs';
const TAU=2*Math.PI;
export function signedArea(p,a,b,c) {return .5*((p[b][0]-p[a][0])*(p[c][1]-p[a][1])-(p[b][1]-p[a][1])*(p[c][0]-p[a][0]));}

// Compressible 2D Neo-Hookean FEM. Fe = Ds Dm^-1 G^-1;
// W = mu/2 (tr(Fe^T Fe)-2-2 log J) + K/2 (log J)^2.
// G grows along the reference tangent only. Shared nodes bond both materials.
export class CortexSim {
  constructor({thickness=.16,ratio=5,seed=42,growth=1.9}={}) {
    if(!(thickness>=.06&&thickness<=.30&&ratio>=1&&ratio<=12&&growth>=1&&growth<=2.2))throw new RangeError('Cortex parameters out of range');
    this.thickness=thickness;this.ratio=ratio;this.seed=seed;this.targetGrowth=growth;
    this.steps=0;this.progress=0;this.rejected=0;this.contacts=0;
    this.sectors=80;this.layers=8;this.positions=[[0,0]];this.triangles=[];this.elements=[];
    const n=this.sectors,rng=random(seed),noise=Array.from({length:25},()=>[rng()*TAU,rng()-.5]);
    for(let k=1;k<=this.layers;k++) {
      const r=k<=4?(1-thickness)*k/4:1-thickness+thickness*(k-4)/4;
      for(let j=0;j<n;j++) {
        const a=j*TAU/n, perturb=noise.reduce((s,[phase,amp],i)=>s+amp*Math.cos((i+2)*a+phase),0)*.00032*r*r;
        this.positions.push([(r+perturb)*Math.cos(a),(r+perturb)*Math.sin(a)]);
      }
    }
    this.reference=this.positions.map(p=>[...p]);
    const id=(k,j)=>1+(k-1)*n+(j+n)%n;
    for(let j=0;j<n;j++)this.triangles.push([0,id(1,j),id(1,j+1)]);
    for(let k=1;k<this.layers;k++)for(let j=0;j<n;j++) {
      const a=id(k,j),b=id(k+1,j),c=id(k+1,j+1),d=id(k,j+1);
      if(j%2)this.triangles.push([a,b,d],[b,c,d]);else this.triangles.push([a,b,c],[a,c,d]);
    }
    this.mass=new Float64Array(this.positions.length);
    this.boundary=Array.from({length:n},(_,j)=>id(this.layers,j));
    this.interface=Array.from({length:n},(_,j)=>id(4,j));
    this.triangles.forEach(t=>{
      const [a,b,c]=t.map(i=>this.reference[i]),d00=b[0]-a[0],d01=c[0]-a[0],d10=b[1]-a[1],d11=c[1]-a[1],det=d00*d11-d01*d10;
      const x=(a[0]+b[0]+c[0])/3,y=(a[1]+b[1]+c[1])/3,r=Math.hypot(x,y);
      const cortex=r>1-thickness-.0001, tx=-y/r,ty=x/r;
      const area=det/2;
      this.elements.push({t,area,inv:[d11/det,-d01/det,-d10/det,d00/det],tx,ty,cortex,mu:cortex?ratio:1,strain:0,J:1});
      for(const i of t)this.mass[i]+=area/3;
    });
    this.velocity=this.positions.map(()=>[0,0]);
  }
  // Returns actual elastic energy and its forces; useful for independent finite differences.
  forces(progress=this.progress,positions=this.positions) {
    const f=positions.map(()=>[0,0]);let energy=0;
    for(const e of this.elements) {
      const g=e.cortex?1+(this.targetGrowth-1)*progress:1,q=1/g-1;
      const G=[1+q*e.tx*e.tx,q*e.tx*e.ty,q*e.tx*e.ty,1+q*e.ty*e.ty],m=e.inv;
      const B=[m[0]*G[0]+m[1]*G[2],m[0]*G[1]+m[1]*G[3],m[2]*G[0]+m[3]*G[2],m[2]*G[1]+m[3]*G[3]];
      const [ia,ib,ic]=e.t,[a,b,c]=e.t.map(i=>positions[i]);
      const u=b[0]-a[0],v=c[0]-a[0],w=b[1]-a[1],z=c[1]-a[1];
      const F=[u*B[0]+v*B[2],u*B[1]+v*B[3],w*B[0]+z*B[2],w*B[1]+z*B[3]];
      const J=F[0]*F[3]-F[1]*F[2];
      if(J<=0)throw new Error('Inverted elastic element');
      const log=Math.log(J),mu=e.mu,K=5*mu,I=F.reduce((s,x)=>s+x*x,0),co=(K*log-mu)/J;
      const P=[mu*F[0]+co*F[3],mu*F[1]-co*F[2],mu*F[2]-co*F[1],mu*F[3]+co*F[0]];
      const A=e.area*g;
      const fb=[-A*(P[0]*B[0]+P[1]*B[1]),-A*(P[2]*B[0]+P[3]*B[1])];
      const fc=[-A*(P[0]*B[2]+P[1]*B[3]),-A*(P[2]*B[2]+P[3]*B[3])];
      for(let k=0;k<2;k++){f[ib][k]+=fb[k];f[ic][k]+=fc[k];f[ia][k]-=fb[k]+fc[k];}
      e.J=J;e.strain=Math.sqrt(Math.max(0,I/J-2));
      energy+=A*(mu*.5*(I-2-2*log)+K*.5*log*log);
    }
    return {f,energy};
  }
  contactForces(f) {
    // Boundary point/segment penalty; spatial bins cover expanded segment AABBs.
    const p=this.positions,n=this.sectors,h=.035,bins=new Map();this.contacts=0;
    for(let j=0;j<n;j++) {
      const a=p[this.boundary[j]],b=p[this.boundary[(j+1)%n]];
      for(let x=Math.floor((Math.min(a[0],b[0])-h)/h);x<=Math.floor((Math.max(a[0],b[0])+h)/h);x++)
        for(let y=Math.floor((Math.min(a[1],b[1])-h)/h);y<=Math.floor((Math.max(a[1],b[1])+h)/h);y++) {
          const k=`${x},${y}`;if(!bins.has(k))bins.set(k,[]);bins.get(k).push(j);
        }
    }
    for(let i=0;i<n;i++) {
      const vi=this.boundary[i],v=p[vi],k=`${Math.floor(v[0]/h)},${Math.floor(v[1]/h)}`;
      for(const j of bins.get(k)||[]) {
        const sep=(i-j+n)%n;if(sep<=2||sep>=n-1)continue;
        const ai=this.boundary[j],bi=this.boundary[(j+1)%n],a=p[ai],b=p[bi],dx=b[0]-a[0],dy=b[1]-a[1];
        const t=clamp(((v[0]-a[0])*dx+(v[1]-a[1])*dy)/(dx*dx+dy*dy),0,1),rx=v[0]-a[0]-t*dx,ry=v[1]-a[1]-t*dy,d=Math.hypot(rx,ry);
        if(d>=h||d<1e-9)continue;
        const mag=.8*(h-d)/d;this.contacts++;
        for(let c=0;c<2;c++){const force=mag*(c===0?rx:ry);f[vi][c]+=force;f[ai][c]-=(1-t)*force;f[bi][c]-=t*force;}
      }
    }
  }
  step(count=1) {for(let i=0;i<count;i++)this.substep();}
  substep() {
    this.progress=Math.min(1,(this.steps+1)/7500);
    const {f}=this.forces();this.contactForces(f);
    const dt=.0007*Math.sqrt(5/this.ratio)*Math.min(1,this.thickness/.12),p=this.positions;
    const next=p.map((v,i)=>v.map((x,k)=>{
      this.velocity[i][k]=.985*this.velocity[i][k]+dt*f[i][k]/this.mass[i];
      return x+dt*this.velocity[i][k];
    }));
    // Backtrack the complete proposed update against signed material areas.
    // This is an orientation guard, not a no-intersection certificate.
    let scale=1,valid=false;
    for(let back=0;back<14;back++) {
      valid=this.elements.every(e=>{
        const [a,b,c]=e.t.map(i=>p[i].map((x,k)=>x+scale*(next[i][k]-x)));
        return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])>e.area*.16;
      });
      if(valid)break;scale*=.5;
    }
    if(valid)for(let i=0;i<p.length;i++)for(let k=0;k<2;k++)p[i][k]+=scale*(next[i][k]-p[i][k]);
    if(!valid||scale<1){this.rejected++;for(const v of this.velocity){v[0]*=.2;v[1]*=.2;}}
    this.steps++;
  }
  stats() {
    const rs=this.boundary.map(i=>Math.hypot(...this.positions[i])),mean=rs.reduce((s,x)=>s+x,0)/rs.length;
    const deviations=rs.map(r=>r-mean),amplitude=Math.sqrt(deviations.reduce((s,x)=>s+x*x,0)/rs.length);
    let dominantMode=0,power=0;
    for(let k=3;k<=this.sectors/3;k++) {
      let c=0,s=0;for(let j=0;j<rs.length;j++){c+=deviations[j]*Math.cos(TAU*k*j/rs.length);s+=deviations[j]*Math.sin(TAU*k*j/rs.length);}
      if(c*c+s*s>power){power=c*c+s*s;dominantMode=k;}
    }
    return {steps:this.steps,progress:this.progress,amplitude,dominantMode,contacts:this.contacts,rejected:this.rejected,minAreaRatio:Math.min(...this.elements.map(e=>signedArea(this.positions,...e.t)/e.area))};
  }
}
