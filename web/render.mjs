import {inputPositions} from './model.mjs';

// Original positions are uploaded directly. Averaging normals affects light only.
export function normals(p,f) {
  const n=new Float32Array(p.length);
  for(let i=0;i<f.length;i+=3){const a=f[i]*3,b=f[i+1]*3,c=f[i+2]*3;
    const u=[p[b]-p[a],p[b+1]-p[a+1],p[b+2]-p[a+2]],v=[p[c]-p[a],p[c+1]-p[a+1],p[c+2]-p[a+2]];
    const q=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]];
    for(const j of [a,b,c])for(let k=0;k<3;k++)n[j+k]+=q[k];
  }
  for(let i=0;i<n.length;i+=3){const d=Math.hypot(n[i],n[i+1],n[i+2])||1;for(let k=0;k<3;k++)n[i+k]/=d;}return n;
}
export function cameraMatrix(camera) {
  const a=camera.az,e=camera.el,c=Math.cos(a),s=Math.sin(a),ce=Math.cos(e),se=Math.sin(e);
  // A proper rotation: right × up = toward-camera (determinant +1).
  return new Float32Array([c,se*s,-ce*s,-s,se*c,-ce*c,0,ce,se]);
}
export const DEFAULT_CAMERA=Object.freeze({az:-.45,el:.68,zoom:1});
export function surfaceVertices(frame,input=false) {
  const p=input?inputPositions(frame):frame.positions,ns=normals(p,frame.faces);
  const vertices=new Float32Array(frame.faces.length*7);
  frame.faces.forEach((id,j)=>{vertices.set(p.subarray(id*3,id*3+3),j*7);vertices.set(ns.subarray(id*3,id*3+3),j*7+3);vertices[j*7+6]=frame.lambda[Math.floor(j/3)];});
  return vertices;
}
const VS=`attribute vec3 position;attribute vec3 normal;attribute float growth;
uniform mat3 view;uniform vec3 center;uniform vec2 extent;uniform float pointSize;
varying vec3 N;varying float L;
void main(){vec3 p=view*(position-center);gl_Position=vec4(p.xy/extent,-p.z/8.,1.);N=view*normal;L=growth;gl_PointSize=pointSize;}`;
const FS=`precision highp float;varying vec3 N;varying float L;uniform int mode;uniform bool growing;
void main(){if(mode==2){vec2 d=gl_PointCoord-vec2(.5);if(dot(d,d)>.25)discard;gl_FragColor=vec4(1.,.73,.39,1.);return;}
if(mode==1){gl_FragColor=vec4(.84,.84,.84,1.);return;}
vec3 n=normalize(N);if(!gl_FrontFacing)n=-n;
vec3 key=normalize(vec3(-.85,.45,.65));vec3 fill=normalize(vec3(.7,-.4,.6));
float diffuse=max(0.,dot(n,key));float rim=pow(1.-abs(n.z),3.);
float spec=pow(max(0.,dot(n,normalize(key+vec3(0.,0.,1.)))),28.);
vec3 base=vec3(.69,.675,.65);if(growing)base=mix(vec3(.5),vec3(.91,.59,.25),clamp(L-1.,0.,1.));
vec3 colour=base*(.13+.88*diffuse+.12*max(0.,dot(n,fill)))+vec3(.32)*spec+vec3(.08)*rim;
gl_FragColor=vec4(pow(colour,vec3(.95)),1.);}`;

export class SurfaceRenderer {
  constructor(canvas) {
    this.canvas=canvas;this.gl=canvas.getContext('webgl',{antialias:true,alpha:false,preserveDrawingBuffer:true});
    if(!this.gl)throw Error('WebGL unavailable');
    const gl=this.gl;
    const shader=(type,source)=>{const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));return s;};
    this.program=gl.createProgram();gl.attachShader(this.program,shader(gl.VERTEX_SHADER,VS));gl.attachShader(this.program,shader(gl.FRAGMENT_SHADER,FS));gl.linkProgram(this.program);
    if(!gl.getProgramParameter(this.program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(this.program));
    this.a={};for(const name of ['position','normal','growth'])this.a[name]=gl.getAttribLocation(this.program,name);
    this.u={};for(const name of ['view','center','extent','mode','growing','pointSize'])this.u[name]=gl.getUniformLocation(this.program,name);
    this.buffer=gl.createBuffer();this.cache=new WeakMap();this.uploads=[];
  }
  clear(){const gl=this.gl,dpr=Math.min(devicePixelRatio||1,2),c=this.canvas;const w=Math.round(c.clientWidth*dpr),h=Math.round(c.clientHeight*dpr);if(c.width!==w||c.height!==h){c.width=w;c.height=h;}gl.disable(gl.SCISSOR_TEST);gl.clearColor(0,0,0,1);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);this.uploads=[];}
  draw(frame,rect,camera,{input=false,growth=false,boundary=false,point=null}={}) {
    if(!frame)return;
    const gl=this.gl,dpr=this.canvas.width/this.canvas.clientWidth;
    gl.viewport(Math.round(rect.x*dpr),Math.round((this.canvas.clientHeight-rect.y-rect.h)*dpr),Math.round(rect.w*dpr),Math.round(rect.h*dpr));
    gl.useProgram(this.program);gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);gl.disable(gl.CULL_FACE);
    const aspect=rect.w/rect.h,halfWidth=Math.max(1.48,aspect*.88)/camera.zoom;
    gl.uniformMatrix3fv(this.u.view,false,cameraMatrix(camera));gl.uniform3fv(this.u.center,frame.center);
    gl.uniform2f(this.u.extent,halfWidth,halfWidth/aspect);gl.uniform1i(this.u.growing,growth);
    let cached=this.cache.get(frame);
    if(!cached){cached={};this.cache.set(frame,cached);}
    const p=input?(cached.inputP ||= inputPositions(frame)):frame.positions;
    const key=input?'input':'output';
    let vertices=cached[key];
    if(!vertices){vertices=surfaceVertices(frame,input);cached[key]=vertices;}
    this.bind(vertices);gl.uniform1i(this.u.mode,0);gl.drawArrays(gl.TRIANGLES,0,frame.faces.length);
    this.uploads.push({id:frame.id,frame:frame.fi,input,vertexCount:frame.faces.length,rect,halfWidth,center:frame.center});
    if(boundary){const lines=[];
      if(frame.fixedEdges){for(const edge of frame.fixedEdges)for(const id of edge)lines.push(...p.subarray(3*id,3*id+3),0,0,1,1);}
      else for(let j=0;j<frame.fixed.length;j++)for(const id of [frame.fixed[j],frame.fixed[(j+1)%frame.fixed.length]])lines.push(...p.subarray(3*id,3*id+3),0,0,1,1);
      gl.disable(gl.DEPTH_TEST);this.bind(Float32Array.from(lines));gl.uniform1i(this.u.mode,1);gl.drawArrays(gl.LINES,0,lines.length/7);}
    if(point!=null){const q=point,xyz=input?Array.from(p.subarray(q.id*3,q.id*3+3)):q.xyz;
      this.uploads[this.uploads.length-1].point={id:q.id,theta:q.theta,xyz:[...xyz]};
      this.bind(new Float32Array([...xyz,0,0,1,1]));gl.disable(gl.DEPTH_TEST);gl.uniform1i(this.u.mode,2);gl.uniform1f(this.u.pointSize,10*dpr);gl.drawArrays(gl.POINTS,0,1);}
  }
  bind(vertices){const gl=this.gl;gl.bindBuffer(gl.ARRAY_BUFFER,this.buffer);gl.bufferData(gl.ARRAY_BUFFER,vertices,gl.DYNAMIC_DRAW);for(const [name,size,offset]of [['position',3,0],['normal',3,12],['growth',1,24]]){gl.enableVertexAttribArray(this.a[name]);gl.vertexAttribPointer(this.a[name],size,gl.FLOAT,false,28,offset);}}
}
