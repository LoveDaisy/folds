// Positions enter WebGL unchanged except the normal binary64 -> binary32 conversion.
export function rotation({az,el}){const c=Math.cos(az),s=Math.sin(az),ce=Math.cos(el),se=Math.sin(el);return new Float32Array([c,se*s,-ce*s,-s,se*c,-ce*c,0,ce,se]);}
export function normals(p,f){const n=new Float32Array(p.length);for(let i=0;i<f.length;i+=3){const a=3*f[i],b=3*f[i+1],c=3*f[i+2],u=[p[b]-p[a],p[b+1]-p[a+1],p[b+2]-p[a+2]],v=[p[c]-p[a],p[c+1]-p[a+1],p[c+2]-p[a+2]],q=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]];for(const j of [a,b,c])for(let k=0;k<3;k++)n[j+k]+=q[k];}for(let i=0;i<n.length;i+=3){const l=Math.hypot(...n.subarray(i,i+3))||1;for(let k=0;k<3;k++)n[i+k]/=l;}return n;}
// Average only across nearby face normals: an acute fold keeps separate corner normals.
export function creaseNormals(p,f,angle=35){
  const face=[],incident=Array.from({length:p.length/3},()=>[]),out=new Float32Array(f.length*3),cutoff=Math.cos(angle*Math.PI/180);
  for(let j=0;j<f.length;j+=3){const a=3*f[j],b=3*f[j+1],c=3*f[j+2],u=[p[b]-p[a],p[b+1]-p[a+1],p[b+2]-p[a+2]],v=[p[c]-p[a],p[c+1]-p[a+1],p[c+2]-p[a+2]],n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]],l=Math.hypot(...n);face.push({n,l});for(let k=0;k<3;k++)incident[f[j+k]].push(j/3);}
  for(let j=0;j<f.length;j++){const a=face[Math.floor(j/3)],sum=[0,0,0];for(const id of incident[f[j]]){const b=face[id];if(a.n.reduce((v,x,k)=>v+x*b.n[k],0)/(a.l*b.l)>=cutoff)for(let k=0;k<3;k++)sum[k]+=b.n[k];}const l=Math.hypot(...sum);for(let k=0;k<3;k++)out[3*j+k]=sum[k]/l;}
  return out;
}
const VS=`attribute vec3 position;attribute vec3 normal;attribute float field;attribute float active;
uniform mat3 view;uniform vec3 center;uniform vec2 extent;uniform float pointSize;
varying vec3 N;varying float L;varying float A;
void main(){vec3 p=view*(position-center);gl_Position=vec4(p.xy/extent,-p.z/16.,1.);N=view*normal;L=field;A=active;gl_PointSize=pointSize;}`;
const FS=`precision highp float;varying vec3 N;varying float L;varying float A;
uniform int mode;uniform bool fieldOn;uniform bool contactOn;uniform bool detailFieldOn;uniform float pixelRatio;uniform float fieldMax;
void main(){if(mode>0){if((mode==3||mode==4)&&distance(gl_PointCoord,vec2(.5))>.5)discard;gl_FragColor= (mode==2||mode==4)?vec4(.91,.71,.45,1.):vec4(.83,.83,.83,1.);return;}
vec3 n=normalize(N);if(!gl_FrontFacing)n=-n;
vec3 light=normalize(vec3(-.9,.55,.5));vec3 fill=normalize(vec3(.8,-.4,.5));
float key=max(0.,dot(n,light));float side=max(0.,dot(n,fill));float rim=pow(1.-abs(n.z),3.);
float spec=pow(max(0.,dot(n,normalize(light+vec3(0.,0.,1.)))),38.);
vec3 base=gl_FrontFacing?vec3(.84,.83,.81):vec3(.48,.50,.53);
if(fieldOn)base=mix(vec3(.30),vec3(.91,.65,.31),clamp((L-1.)/(fieldMax-1.),0.,1.));
// Sparse cyan ink shares the surface's light and depth; gaps keep the actual lambda color.
if(contactOn&&A>.5){if(!detailFieldOn)base=vec3(.94,.66,.30);
else if(mod((gl_FragCoord.x+gl_FragCoord.y)/pixelRatio,9.)<2.5)base=vec3(.18,.82,.94);}
vec3 color=base*(.34+.70*key+.24*side)+vec3(.20)*spec+vec3(.075)*rim;
gl_FragColor=vec4(color,1.);}`;

export class Renderer{
  constructor(canvas){this.canvas=canvas;const gl=this.gl=canvas.getContext('webgl',{alpha:false,antialias:true,preserveDrawingBuffer:true});if(!gl)throw Error('浏览器无法创建 WebGL，请启用图形加速后重试。');const shader=(type,source)=>{const s=gl.createShader(type);gl.shaderSource(s,source);gl.compileShader(s);if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));return s;};this.program=gl.createProgram();gl.attachShader(this.program,shader(gl.VERTEX_SHADER,VS));gl.attachShader(this.program,shader(gl.FRAGMENT_SHADER,FS));gl.linkProgram(this.program);if(!gl.getProgramParameter(this.program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(this.program));this.a={};for(const n of ['position','normal','field','active'])this.a[n]=gl.getAttribLocation(this.program,n);this.u={};for(const n of ['view','center','extent','pointSize','mode','fieldOn','contactOn','detailFieldOn','pixelRatio','fieldMax'])this.u[n]=gl.getUniformLocation(this.program,n);this.buffer=gl.createBuffer();this.uploads=[];}
  clear(){const c=this.canvas,g=this.gl,d=Math.min(devicePixelRatio||1,2);if(c.width!==Math.round(c.clientWidth*d)||c.height!==Math.round(c.clientHeight*d)){c.width=Math.round(c.clientWidth*d);c.height=Math.round(c.clientHeight*d);}g.disable(g.SCISSOR_TEST);g.clearColor(0,0,0,1);g.clear(g.COLOR_BUFFER_BIT|g.DEPTH_BUFFER_BIT);this.uploads=[];}
  bind(data){const g=this.gl;g.bindBuffer(g.ARRAY_BUFFER,this.buffer);g.bufferData(g.ARRAY_BUFFER,data,g.DYNAMIC_DRAW);for(const [name,size,offset]of [['position',3,0],['normal',3,12],['field',1,24],['active',1,28]]){g.enableVertexAttribArray(this.a[name]);g.vertexAttribPointer(this.a[name],size,g.FLOAT,false,32,offset);}}
  draw(frame,rect,camera,{slot,center,halfHeight,input,contacts,lambdaMax,trace,detail}){
    if(!frame)return;const g=this.gl,d=this.canvas.width/this.canvas.clientWidth,mat=rotation(camera),material=input==='material';
    const p=material?frame.flat:frame.positions,n=normals(p,frame.faces),corner=frame.rec.scene==='overfold'?creaseNormals(p,frame.faces):null,active=new Set(detail?frame.mesh.materialDetail.faces:frame.rec.scene==='coil'?frame.rec.geometry.active.flatMap(v=>v.face_pair):[]);
    const data=new Float32Array(frame.faces.length*8);frame.faces.forEach((id,j)=>{data.set(p.subarray(3*id,3*id+3),8*j);data.set(corner?corner.subarray(3*j,3*j+3):n.subarray(3*id,3*id+3),8*j+3);data[8*j+6]=frame.lambda[Math.floor(j/3)];data[8*j+7]=active.has(Math.floor(j/3))?1:0;});
    const viewport=[Math.round(rect.x*d),Math.round((this.canvas.clientHeight-rect.y-rect.h)*d),Math.round(rect.w*d),Math.round(rect.h*d)];
    g.viewport(...viewport);g.enable(g.SCISSOR_TEST);g.scissor(...viewport);g.clear(g.DEPTH_BUFFER_BIT);g.useProgram(this.program);g.enable(g.DEPTH_TEST);g.depthFunc(g.LEQUAL);g.disable(g.CULL_FACE);
    g.uniformMatrix3fv(this.u.view,false,mat);g.uniform3fv(this.u.center,center);g.uniform2f(this.u.extent,halfHeight*viewport[2]/viewport[3]/camera.zoom,halfHeight/camera.zoom);g.uniform1f(this.u.pointSize,6*d);g.uniform1f(this.u.fieldMax,lambdaMax);g.uniform1i(this.u.mode,0);g.uniform1i(this.u.fieldOn,frame.rec.scene!=='coil'&&input!=='shape');g.uniform1i(this.u.contactOn,detail||contacts&&!material);g.uniform1i(this.u.detailFieldOn,Boolean(detail&&input!=='shape'));g.uniform1f(this.u.pixelRatio,d);g.enable(g.POLYGON_OFFSET_FILL);g.polygonOffset(1,1);this.bind(data);g.drawArrays(g.TRIANGLES,0,frame.faces.length);g.disable(g.POLYGON_OFFSET_FILL);
    // Receipt mirrors an actual surface draw, never a planned upload.
    this.uploads.push({slot,case:frame.rec.case,scene:frame.rec.scene,frame:frame.rec.frame,state:frame.rec.state,value:frame.rec.value,material,rect,center:[...center],halfHeight,zoom:camera.zoom,count:frame.faces.length});
    const vertices=ids=>Float32Array.from(ids.flatMap(id=>[...p.subarray(3*id,3*id+3),0,0,1,1,0]));
    const edges=new Map();for(let i=0;i<frame.faces.length;i+=3)for(const [a,b]of [[frame.faces[i],frame.faces[i+1]],[frame.faces[i+1],frame.faces[i+2]],[frame.faces[i+2],frame.faces[i]]]){const key=[a,b].sort((x,y)=>x-y).join(',');edges.set(key,(edges.get(key)||0)+1);}
    g.uniform1i(this.u.mode,1);this.bind(vertices([...edges].filter(([,count])=>count===1).flatMap(([key])=>key.split(',').map(Number))));g.drawArrays(g.LINES,0,[...edges.values()].filter(n=>n===1).length*2);
    if(frame.rec.scene==='fork'&&trace){g.uniform1i(this.u.mode,2);this.bind(vertices(frame.mesh.trace));g.drawArrays(g.LINE_STRIP,0,frame.mesh.trace.length);g.uniform1f(this.u.pointSize,5*d);g.uniform1i(this.u.mode,4);this.bind(vertices(frame.rec.trace.vertices));g.drawArrays(g.POINTS,0,frame.rec.trace.vertices.length);}
    g.disable(g.DEPTH_TEST);g.uniform1f(this.u.pointSize,(frame.rec.scene==='frond'?3:6)*d);this.bind(vertices(frame.fixed));g.uniform1i(this.u.mode,3);g.drawArrays(g.POINTS,0,frame.fixed.length);
    if(frame.rec.scene==='coil'&&contacts&&!material){const xyz=frame.rec.geometry.remote_minimum.xyz;g.uniform1i(this.u.mode,2);this.bind(Float32Array.from(xyz.flatMap(p=>[...p,0,0,1,1,0])));g.drawArrays(g.LINES,0,2);g.uniform1i(this.u.mode,4);g.drawArrays(g.POINTS,0,2);}
    if(frame.rec.scene==='coil'&&input!=='shape'){
      const angle=frame.config.sheet.angle,half=.085/2,arrows=[];
      const xs=frame.mesh.X.map(p=>p[0]),ys=frame.mesh.X.map(p=>p[1]),xmin=Math.min(...xs),xmax=Math.max(...xs),y=(Math.min(...ys)+Math.max(...ys))/2;
      for(const t of [.2,.4,.6,.8]){const center=[xmin+(xmax-xmin)*t,y,0],v=[Math.cos(angle)*half,Math.sin(angle)*half,0];for(const sign of [-1,1])arrows.push(...center.map((x,k)=>x+sign*v[k]),0,0,1,1,0);}
      // Material directions are only drawn on the flat input: they do not prescribe XYZ.
      if(material){g.uniform1i(this.u.mode,2);this.bind(new Float32Array(arrows));g.drawArrays(g.LINES,0,arrows.length/8);}
    }
  }
}
