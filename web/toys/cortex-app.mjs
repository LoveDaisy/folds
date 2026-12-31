import {CortexSim} from './cortex-sim.mjs';
import {$,setupPage,fail,animate} from './runtime.mjs';
setupPage();
let sim,paused=matchMedia('(prefers-reduced-motion: reduce)').matches;
const canvas=$('canvas'),ctx=canvas.getContext('2d');
function reset(){const thickness=Number($('thickness').value)/100,ratio=Number($('ratio').value);sim=new CortexSim({thickness,ratio});$('thickness-value').textContent=`${Math.round(thickness*100)}% R`;$('ratio-value').textContent=`${ratio.toFixed(1)}×`;}
function playback(){$('play').textContent=paused?'继续生长':'暂停';$('play').setAttribute('aria-pressed',String(!paused));}
$('play').onclick=()=>{paused=!paused;playback();};$('reset').onclick=reset;
$('thickness').oninput=reset;$('ratio').oninput=reset;
$('overlay').onchange=()=>{
  const strain=$('overlay').value==='strain';$('legend').hidden=strain;
  $('overlay-note').textContent=strain?'暗 → 琥珀：弹性畸变 0 → 1。颜色由当前弹性变形计算。':'棕色外层沿切向增加自然长度，浅色内核随之变形。';
};
function draw(){
  const dpr=Math.min(devicePixelRatio||1,2),w=canvas.clientWidth,h=canvas.clientHeight;
  if(canvas.width!==Math.round(w*dpr)||canvas.height!==Math.round(h*dpr)){canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);}
  ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
  const p=sim.positions,extent=Math.max(1.40,...p.map(p=>Math.hypot(...p))),scale=Math.min(w,h)*.41/extent;
  const screen=i=>[w/2+p[i][0]*scale,h/2-p[i][1]*scale];
  const path=indices=>{ctx.beginPath();indices.forEach((i,j)=>{const [x,y]=screen(i);if(j)ctx.lineTo(x,y);else ctx.moveTo(x,y);});ctx.closePath();};
  // Material silhouettes avoid hairline seams at triangle boundaries.
  if($('overlay').value!=='strain') {
    path(sim.boundary);ctx.fillStyle='#a77d56';ctx.fill();path(sim.interface);ctx.fillStyle='#ddd7c8';ctx.fill();
  }
  if($('overlay').value==='strain') {
    sim.forces(); // Recompute visualization on the displayed positions, including while paused.
    for(const e of sim.elements) {
      path(e.t);const t=Math.min(1,e.strain),r=Math.round(45+187*t),g=Math.round(45+136*t),b=Math.round(45+71*t);
      ctx.fillStyle=`rgb(${r},${g},${b})`;ctx.fill();ctx.strokeStyle=ctx.fillStyle;ctx.lineWidth=.5;ctx.stroke();
    }
  }
  if($('overlay').value==='mesh') {
    ctx.beginPath();for(const t of sim.triangles){const [a,b,c]=t.map(screen);ctx.moveTo(...a);ctx.lineTo(...b);ctx.lineTo(...c);ctx.closePath();}
    ctx.strokeStyle='#0008';ctx.lineWidth=.55;ctx.stroke();
  }
  path(sim.boundary);ctx.strokeStyle='#d6b48c';ctx.lineWidth=1;ctx.stroke();
  if($('overlay').value!=='strain'){path(sim.interface);ctx.strokeStyle='#6e523a';ctx.lineWidth=.8;ctx.stroke();}
}
try {
  if(!ctx)throw new Error('浏览器无法创建 Canvas 2D 画布。');reset();playback();
  window.toy={snapshot:()=>({kind:'cortex',...sim.stats(),thickness:sim.thickness,ratio:sim.ratio,paused,triangles:sim.triangles.length})};
  animate({advance:()=>sim.step(),render:draw,paused:()=>paused,maxSteps:32,budget:8,onStats:({fps,cost})=>{
    $('state').textContent=paused?'已暂停':sim.progress<1?'皮层正在切向生长':'自然长度已到 · 继续松弛';
    $('growth-count').textContent=`自然切向长度 ×${(1+.9*sim.progress).toFixed(2)}`;
    $('timing').textContent=`${Math.round(fps)} fps · ${cost.toFixed(1)} ms 计算`;
  }});
}catch(e){fail(e);}
