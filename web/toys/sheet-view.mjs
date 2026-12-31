import {cross,sub,clamp} from './math.mjs';
export class SheetView {
  constructor(canvas) {
    this.canvas=canvas;this.yaw=.35;this.pitch=.85;this.distance=3.6;
    const gl=canvas.getContext('webgl2',{antialias:true,alpha:false});
    if(!gl)throw new Error('此实验需要 WebGL 2。请在支持 WebGL 的浏览器中打开。');
    this.gl=gl;
    const vertex=`#version 300 es
    in vec3 position; in vec3 normal; in float field; in vec3 bary;
    uniform vec3 right;uniform vec3 up;uniform vec3 forward;uniform float distance;uniform float aspect;
    out vec3 N;out vec3 B;out vec3 V;out float G;
    void main(){vec3 p=position-vec3(0,0,.12);float depth=distance-dot(p,forward);
      gl_Position=vec4(2.8*dot(p,right)/aspect,2.8*dot(p,up),1.00334*depth-.10017,depth);
      N=normal;B=bary;G=field;V=normalize(forward*distance-p);}`;
    const fragment=`#version 300 es
    precision highp float;in vec3 N;in vec3 B;in vec3 V;in float G;uniform int mode;out vec4 color;
    void main(){vec3 n=normalize(N);if(!gl_FrontFacing)n=-n;
      vec3 light=normalize(vec3(-.4,-.5,1));float diff=max(0.,dot(n,light));
      float soft=.18+.70*diff+.18*max(0.,dot(-n,light));
      vec3 base=gl_FrontFacing?vec3(.76,.49,.25):vec3(.40,.23,.13);
      vec3 c=base*soft+vec3(.45,.34,.21)*pow(max(0.,dot(n,normalize(light+V))),32.)*.35;
      if(mode==2)c=mix(vec3(.17,.18,.19),vec3(.96,.64,.27),clamp(G/3.,0.,1.))*(.45+.55*diff);
      if(mode==1){vec3 d=fwidth(B);vec3 edge=smoothstep(vec3(0.),d*1.05,B);float t=min(min(edge.x,edge.y),edge.z);c=mix(vec3(.72,.69,.63),vec3(.055),t);}
      color=vec4(pow(max(c,vec3(0.)),vec3(.85)),1);}`;
    const shader=(type,source)=>{const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw new Error(gl.getShaderInfoLog(s));return s;};
    this.program=gl.createProgram();gl.attachShader(this.program,shader(gl.VERTEX_SHADER,vertex));gl.attachShader(this.program,shader(gl.FRAGMENT_SHADER,fragment));gl.linkProgram(this.program);
    if(!gl.getProgramParameter(this.program,gl.LINK_STATUS))throw new Error(gl.getProgramInfoLog(this.program));
    gl.useProgram(this.program);this.buffer=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,this.buffer);
    for(const [name,size,offset] of [['position',3,0],['normal',3,3],['field',1,6],['bary',3,7]]) {
      const loc=gl.getAttribLocation(this.program,name);gl.enableVertexAttribArray(loc);gl.vertexAttribPointer(loc,size,gl.FLOAT,false,40,offset*4);
    }
    this.uniforms=Object.fromEntries(['right','up','forward','distance','aspect','mode'].map(k=>[k,gl.getUniformLocation(this.program,k)]));
    gl.enable(gl.DEPTH_TEST);gl.clearColor(0,0,0,1);
    canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();this.lost=true;});
  }
  basis(){const y=this.yaw,p=this.pitch;return {right:[Math.cos(y),Math.sin(y),0],up:[-Math.sin(y)*Math.sin(p),Math.cos(y)*Math.sin(p),Math.cos(p)],forward:[Math.sin(y)*Math.cos(p),-Math.cos(y)*Math.cos(p),Math.sin(p)]};}
  render(sim,mode=0) {
    const gl=this.gl,c=this.canvas,dpr=Math.min(2,devicePixelRatio||1),w=c.clientWidth,h=c.clientHeight;
    if(c.width!==Math.round(w*dpr)||c.height!==Math.round(h*dpr)){c.width=Math.round(w*dpr);c.height=Math.round(h*dpr);gl.viewport(0,0,c.width,c.height);}
    const vs=sim.vertices,ts=sim.triangles;
    // Fit the whole live sheet with an isotropic camera pullback as it grows.
    const radius=Math.max(1,...vs.map(v=>Math.hypot(v.p[0],v.p[1],v.p[2]-.12)));
    this.framing=radius;
    const normals=Array.from({length:vs.length},()=>[0,0,0]);
    for(const [a,b,c]of ts){const n=cross(sub(vs[b].p,vs[a].p),sub(vs[c].p,vs[a].p));for(const i of [a,b,c])for(let k=0;k<3;k++)normals[i][k]+=n[k];}
    for(const n of normals){const l=Math.hypot(...n)||1;for(let k=0;k<3;k++)n[k]/=l;}
    const size=ts.length*30;if(!this.data||this.data.length!==size)this.data=new Float32Array(size);
    let offset=0;
    for(const t of ts)for(let j=0;j<3;j++) {
      const i=t[j],v=vs[i];this.data.set([...v.p,...normals[i],sim.field(v),j===0?1:0,j===1?1:0,j===2?1:0],offset);offset+=10;
    }
    gl.bufferData(gl.ARRAY_BUFFER,this.data,gl.DYNAMIC_DRAW);
    const basis=this.basis();for(const k of ['right','up','forward'])gl.uniform3fv(this.uniforms[k],basis[k]);
    gl.uniform1f(this.uniforms.distance,this.distance*this.framing);gl.uniform1f(this.uniforms.aspect,w/h);gl.uniform1i(this.uniforms.mode,mode);
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);gl.drawArrays(gl.TRIANGLES,0,ts.length*3);
  }
  project(p) {
    const b=this.basis(),q=[p[0],p[1],p[2]-.12],dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0),depth=this.distance*(this.framing||1)-dot(q,b.forward),h=this.canvas.clientHeight;
    return [this.canvas.clientWidth/2+1.4*h*dot(q,b.right)/depth,h/2-1.4*h*dot(q,b.up)/depth,depth];
  }
  pick(sim,x,y) {
    const projected=sim.vertices.map(v=>this.project(v.p));let hit=null,best=Infinity;
    for(const t of sim.triangles) {
      const [a,b,c]=t.map(i=>projected[i]),det=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1]);if(Math.abs(det)<1e-8)continue;
      const u=((b[1]-c[1])*(x-c[0])+(c[0]-b[0])*(y-c[1]))/det,v=((c[1]-a[1])*(x-c[0])+(a[0]-c[0])*(y-c[1]))/det,w=1-u-v;
      if(Math.min(u,v,w)<0)continue;
      // Perspective-correct interpolation matches the visible triangle.
      const weights=[u/a[2],v/b[2],w/c[2]],sum=weights.reduce((s,x)=>s+x,0),depth=1/sum;
      if(depth<best){best=depth;hit=[0,1,2].map(k=>t.reduce((s,i,j)=>s+sim.vertices[i].p[k]*weights[j]/sum,0));}
    }
    return hit;
  }
  orbit(dx,dy){this.yaw-=dx*.008;this.pitch=clamp(this.pitch+dy*.008,-1.4,1.45);}
  zoom(delta){this.distance=clamp(this.distance*Math.exp(delta*.001),2,10);}
}
