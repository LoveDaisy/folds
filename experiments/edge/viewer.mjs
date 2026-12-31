import {loadEdge,frameData,materialRim} from './browser.mjs';
const map=await loadEdge(new URL('./data/v1/',import.meta.url));
const panels=[];
let az=-64*Math.PI/180,el=31*Math.PI/180;
const fmt=x=>x==null?'—':Number(x).toPrecision(6);
function context(canvas){const ratio=devicePixelRatio||1;canvas.width=Math.round(canvas.clientWidth*ratio);canvas.height=Math.round(canvas.clientHeight*ratio);const c=canvas.getContext('2d');c.scale(ratio,ratio);c.clearRect(0,0,canvas.clientWidth,canvas.clientHeight);return [c,canvas.clientWidth,canvas.clientHeight];}
function project(x,y,z,w,h){const u=-Math.sin(az)*x+Math.cos(az)*y,v=-Math.sin(el)*(Math.cos(az)*x+Math.sin(az)*y)+Math.cos(el)*z;const s=Math.min(w/3.5,h/3.1);return [w/2+u*s,h/2-v*s,Math.cos(el)*(Math.cos(az)*x+Math.sin(az)*y)+Math.sin(el)*z];}
function draw(p){
 const f=frameData(map,p.select.value,+p.slider.value),s=f.status,rim=materialRim(f),n=f.positions.length/3;
 p.frame=f;p.root.dataset.run=f.run.id;p.root.dataset.frame=s.frame;
 const [ctx,w,h]=context(p.surface);const points=Array.from({length:n},(_,i)=>project(...f.positions.subarray(3*i,3*i+3),w,h));
 const faces=[];for(let i=0;i<f.faces.length;i+=3){const ids=Array.from(f.faces.subarray(i,i+3));faces.push({ids,depth:ids.reduce((a,j)=>a+points[j][2],0)/3,z:ids.reduce((a,j)=>a+f.positions[3*j+2],0)/3});}
 faces.sort((a,b)=>a.depth-b.depth);
 for(const {ids,z} of faces){const color=Math.max(-1,Math.min(1,z/.5));ctx.fillStyle=color>0?`rgb(${190+color*50},${210-color*110},${206-color*100})`:`rgb(${190+color*90},${210+color*35},${206-color*20})`;ctx.strokeStyle='rgba(30,65,67,.17)';ctx.lineWidth=.35;ctx.beginPath();ids.forEach((j,k)=>k?ctx.lineTo(points[j][0],points[j][1]):ctx.moveTo(points[j][0],points[j][1]));ctx.closePath();ctx.fill();ctx.stroke();}
 ctx.strokeStyle='#143f43';ctx.lineWidth=1.5;ctx.beginPath();Array.from(f.outer).concat([f.outer[0]]).forEach((id,i)=>i?ctx.lineTo(...points[id].slice(0,2)):ctx.moveTo(...points[id].slice(0,2)));ctx.stroke();
 p.number.textContent=`${s.frame+1}/${f.run.frames.length}`;
 p.status.className='status'+(s.usable_equilibrium?'':' bad');
 p.status.textContent=s.usable_equilibrium?(s.visible_k==null?'近乎平坦；主峰隐藏。':'通过一阶力容差与静态零厚度无交检查；二阶稳定性未评估。'):`未验证形态：${s.geometry.status} / force ${s.force_converged}。保留作反例。`;
 p.stats.textContent=`p=${f.run.config.p}  β=${f.run.config.beta}  ${f.run.config.mesh.n}×${f.run.config.mesh.m}  seed=${f.run.config.seed}\ng=${fmt(s.g)}  目标面积增加=${fmt(100*s.area_excess)}%\n外缘 RMS=${fmt(s.rim_rms)}  可用主峰 k=${s.usable_visible_k??'—'}  峰功率占比=${fmt(s.peak_power_fraction)}\n自由梯度∞=${fmt(s.free_gradient_inf)}  外1/4新增面积占比=${fmt(s.outer_quarter_added_area_fraction)}`;
 const [rc,rw,rh]=context(p.rim);rc.strokeStyle='#b5c3bd';rc.beginPath();rc.moveTo(10,rh/2);rc.lineTo(rw-10,rh/2);rc.stroke();rc.strokeStyle='#1c6c70';rc.lineWidth=1.5;rc.beginPath();rim.z.forEach((z,i)=>{const x=10+i/(rim.z.length-1)*(rw-20),y=rh/2-z/.65*(rh/2-8);i?rc.lineTo(x,y):rc.moveTo(x,y);});rc.stroke();
 const [sc,sw,sh]=context(p.spectrum);const total=rim.power.reduce((a,b)=>a+b,0);rim.power.forEach((pow,k)=>{if(k===0)return;const bar=(sw-20)/(rim.power.length-1);sc.fillStyle='#487e7b';const height=total?pow/total*(sh-20):0;sc.fillRect(10+(k-1)*bar,sh-17-height,bar*.8,height);if(k%4===0){sc.fillStyle='#435958';sc.font='10px system-ui';sc.fillText(k,10+(k-1)*bar,sh-3);}});
 p.archive.href=`data/v1/${f.run.archive}/history.npz`;p.config.href=`data/v1/${f.run.archive}/history.json`;
 p.pre.textContent=JSON.stringify({id:f.run.id,frame:s.frame,config:f.run.config,metrics:s,outer_vertex_ids:Array.from(f.outer),outer_xyz:Array.from(f.outer,id=>Array.from(f.positions.subarray(3*id,3*id+3)))},null,2);
}
for(let i=0;i<2;i++){
 const root=document.querySelector('#panel').content.firstElementChild.cloneNode(true);document.querySelector('#panels').append(root);
 const q=s=>root.querySelector(s),p={root,select:q('.run'),slider:q('.frame'),surface:q('.surface'),rim:q('.rim'),spectrum:q('.spectrum'),number:q('.number'),status:q('.status'),stats:q('.stats'),archive:q('.archive'),config:q('.config'),pre:q('pre'),play:q('.play')};
 for(const r of map.index.runs){const o=document.createElement('option');o.value=r.id;o.textContent=r.id;p.select.append(o);}
 p.select.value=map.index.runs[Math.min(i,map.index.runs.length-1)].id;
 function change(){clearInterval(p.timer);p.timer=null;p.play.textContent='播放';const r=map.index.runs.find(r=>r.id===p.select.value);p.slider.max=r.frames.length-1;p.slider.value=Math.max(0,r.frames.findIndex(f=>Math.abs(f.area_excess-.06)<1e-10));draw(p);}
 p.select.onchange=change;p.slider.oninput=()=>draw(p);p.play.onclick=()=>{if(p.timer){clearInterval(p.timer);p.timer=null;p.play.textContent='播放';return;}p.play.textContent='暂停';p.timer=setInterval(()=>{p.slider.value=(+p.slider.value+1)%(+p.slider.max+1);draw(p);},650);};
 let last=null;p.surface.onpointerdown=e=>{last=[e.clientX,e.clientY];p.surface.setPointerCapture(e.pointerId);};p.surface.onpointermove=e=>{if(!last)return;az+=(e.clientX-last[0])*.008;el=Math.max(-1.4,Math.min(1.4,el+(e.clientY-last[1])*.008));last=[e.clientX,e.clientY];panels.forEach(draw);};p.surface.onpointerup=()=>last=null;p.surface.onpointercancel=()=>last=null;
 panels.push(p);change();
}
window.addEventListener('resize',()=>panels.forEach(draw));document.querySelector('#loading').textContent=`${map.index.runs.length} 条真实轨迹 · ${map.index.runs.reduce((n,r)=>n+r.frames.length,0)} 帧 · 两侧帧独立选择，请核对 g / 目标面积。`;
window.edgeViewer={map,panels,draw};
