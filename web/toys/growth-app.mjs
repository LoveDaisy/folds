import {GrowthSim} from './growth-sim.mjs';
import {SheetView} from './sheet-view.mjs';
import {$,setupPage,fail,animate} from './runtime.mjs';
setupPage();
let sim,view,paused=matchMedia('(prefers-reduced-motion: reduce)').matches,tool='orbit',seed=42;
function reset(){sim=new GrowthSim({preset:$('preset').value,collision:$('collision').checked,seed,maxTriangles:innerWidth<600?2400:3600});}
function playback(){ $('play').textContent=paused?'继续生长':'暂停';$('play').setAttribute('aria-pressed',String(!paused)); }
function setTool(value){tool=value;$('viewport').classList.toggle('paint',tool==='paint');for(const k of ['orbit','paint'])$(k).setAttribute('aria-pressed',String(k===tool));$('gesture').textContent=tool==='paint'?'拖动涂生长 · 切换旋转可换个角度':'拖动旋转 · 滚轮缩放';}
$('play').onclick=()=>{paused=!paused;playback();};$('reset').onclick=reset;
$('reseed').onclick=()=>{seed=crypto.getRandomValues(new Uint32Array(1))[0];reset();};
$('preset').onchange=reset;$('collision').onchange=()=>{sim.collision=$('collision').checked;};
$('orbit').onclick=()=>setTool('orbit');$('paint').onclick=()=>setTool('paint');
$('view').onchange=()=>{$('view-note').textContent=['琥珀色薄片的正反面，用光照显出起伏。','每个三角面都在模拟中；长边分裂后网格会更密。','灰 → 琥珀：慢 → 快。画笔改变的是这个材料生长场。'][$('view').value];};
const canvas=$('canvas'),pointers=new Map();let previous=null,pinch=0;
function local(e){const r=canvas.getBoundingClientRect();return[e.clientX-r.left,e.clientY-r.top];}
function paint(x,y){const hit=view.pick(sim,x,y);if(hit)sim.paintAt(hit,.24,.34);}
canvas.addEventListener('pointerdown',e=>{
  if(!view||!sim)return;e.preventDefault();canvas.focus();canvas.setPointerCapture(e.pointerId);
  const xy=local(e);pointers.set(e.pointerId,xy);previous=xy;
  if(pointers.size===1&&tool==='paint')paint(...xy);
  if(pointers.size===2){const [a,b]=[...pointers.values()];pinch=Math.hypot(a[0]-b[0],a[1]-b[1]);}
});
canvas.addEventListener('pointermove',e=>{
  const [x,y]=local(e);$('brush').style.left=`${x}px`;$('brush').style.top=`${y}px`;
  if(!pointers.has(e.pointerId)||!view)return;
  pointers.set(e.pointerId,[x,y]);
  if(pointers.size===2){const [a,b]=[...pointers.values()],d=Math.hypot(a[0]-b[0],a[1]-b[1]);if(pinch&&d)view.zoom(Math.log(pinch/d)*1000);pinch=d;previous=null;return;}
  if(previous){if(tool==='orbit')view.orbit(x-previous[0],y-previous[1]);else{
    const dx=x-previous[0],dy=y-previous[1],n=Math.min(24,Math.max(1,Math.ceil(Math.hypot(dx,dy)/10)));
    for(let k=1;k<=n;k++)paint(previous[0]+dx*k/n,previous[1]+dy*k/n);
  }}previous=[x,y];
});
for(const event of ['pointerup','pointercancel','lostpointercapture'])canvas.addEventListener(event,e=>{pointers.delete(e.pointerId);previous=null;pinch=0;});
canvas.addEventListener('wheel',e=>{if(!view)return;e.preventDefault();view.zoom(e.deltaY);},{passive:false});
canvas.addEventListener('keydown',e=>{
  if(!view)return;const directions={ArrowLeft:[20,0],ArrowRight:[-20,0],ArrowUp:[0,-20],ArrowDown:[0,20]};
  if(directions[e.key]){e.preventDefault();view.orbit(...directions[e.key]);}
  if(['+','=','-'].includes(e.key)){e.preventDefault();view.zoom(e.key==='-'?100:-100);}
});
try {
  reset();view=new SheetView(canvas);playback();
  // Exposed read-only snapshot for a short manual/browser diagnostic, not a second simulation.
  window.toy={snapshot:()=>({kind:'growth',...sim.stats(),seed,paused,tool,paint:sim.vertices.reduce((s,v)=>s+v.paint,0),collision:sim.collision})};
  animate({advance:()=>sim.step(),render:()=>{if(view.lost)throw new Error('WebGL 上下文已丢失，请刷新页面重新开始。');view.render(sim,Number($('view').value));},paused:()=>paused,maxSteps:6,budget:7,onStats:({fps,cost})=>{
    const s=sim.stats();$('mesh-count').textContent=`${s.vertices.toLocaleString()} 顶点 / ${s.triangles.toLocaleString()} 面`;
    $('state').textContent=paused?'已暂停':s.growing?'正在生长':'生长预算已到 · 继续松弛';
    $('timing').textContent=`${Math.round(fps)} fps · ${cost.toFixed(1)} ms 计算`;
  }});
}catch(e){fail(e);}
