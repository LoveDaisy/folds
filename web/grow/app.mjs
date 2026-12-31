import {Library,require} from './data.mjs';
import {Renderer,rotation} from './render.mjs';
import * as growth from './growth.mjs';

const $=id=>document.getElementById(id);
const names={...growth.names,main:'窄自由边',spread:'仍在宽带',aligned:'沿长轴',tilted_deep:'倾斜 +0.45',skew:'原连边',skew_backward:'反向连边'};
const defaults=scene=>({az:scene==='fork'?.35997:scene==='coil'?0:scene==='overfold'?-2.15:.65,el:scene==='fork'?.55:scene==='coil'?1.15:scene==='overfold'?.44:.6,zoom:1});
const maxStep=scene=>scene==='coil'?13:growth.loads[scene].length-1;
const defaultStep=(scene,pair)=>scene==='coil'?(pair==='mesh'?13:9):maxStep(scene);
let state={scene:'frond',pair:'direction',variant:'a',step:3,compare:false,input:'shape',contact:true,camera:defaults('frond')};
let renderer,frames=[],request=null,viewHull=null,index=null,ready=false,error=null,epoch=0,playing=false,timer=null,drawnKey=null,hasPlayed=false;
const library=new Library();
const value=()=>state.scene==='coil'?state.step:growth.loads[state.scene][state.step];
const cases=()=>state.scene==='overfold'?(state.pair==='resolution'?['narrow','refined']:state.pair==='mesh'?['narrow','relinked']:['narrow','spread']):state.scene==='fork'?['edge','broad']:state.scene==='frond'?['main','spread']:state.pair==='direction'?['aligned','tilted_deep']:['skew','skew_backward'];
const target=()=>JSON.stringify([state.scene,state.pair,state.variant,state.step,state.compare,state.input,state.contact,...(growth.modern(state.scene)?[state.trace]:[])]);
// Capture intent before any await. Availability is the accepted display contract,
// independent of whichever records Library.frame happens to return.
function requested(){const scene=state.scene,v=value(),all=cases(),selected=state.compare?all:[all[state.variant==='a'?0:1]];return {key:target(),hull:(scene==='coil'||scene==='overfold'&&state.pair==='resolution'?state.pair:scene)+'/all',slots:selected.map((c,slot)=>({slot,scene,case:c,frame:state.step,value:v,missing:scene==='coil'&&c==='aligned'&&v>9}))};}
function checkFrames(expected,actual){require(actual.length===expected.length,'展示槽位数不匹配');for(const [i,e]of expected.entries()){const f=actual[i],r=f.missing?f:f.rec;require(Boolean(f.missing)===e.missing&&r.scene===e.scene&&r.case===e.case&&r.value===e.value&&(e.missing||r.frame===e.frame),'请求与实际帧身份不匹配，未展示该形态');if(!e.missing)require(f.mesh.scene===e.scene&&f.mesh.case===e.case,'请求与材料身份不匹配');}}
function checkUploads(expected,actual){const visible=expected.filter(e=>!e.missing);require(actual.length===visible.length,'绘制回执数不匹配');for(const [i,e]of visible.entries()){const r=actual[i];require(['slot','scene','case','frame','value'].every(k=>r[k]===e[k]),'请求与绘制回执身份不匹配');}}
const orbit=az=>{const turn=2*Math.PI;return ((az+Math.PI)%turn+turn)%turn-Math.PI;};
const fnum=x=>x.toExponential(5),pct=x=>`${Math.round(x*100)}%`;
function stop(){playing=false;clearTimeout(timer);timer=null;updatePlay();}
function updatePlay(){ $('play').textContent=playing?'暂停':((!hasPlayed||state.step===maxStep(state.scene))?'从平片重放':state.step===0?'播放':'继续播放');}
// One writer for every entry point. At most two history writes per second;
// pending work reads current state, never a captured camera or condition.
let hashTimer=null,lastHashWrite=-Infinity,hashWaiters=[],knownHash=location.hash;
function hashForState(){return '#'+new URLSearchParams({scene:state.scene,pair:state.pair,arm:state.variant,frame:String(state.step),compare:state.compare?'1':'0',input:state.input,contact:state.contact?'1':'0',az:state.camera.az.toFixed(5),el:state.camera.el.toFixed(5),zoom:state.camera.zoom.toFixed(5),trace:state.trace?'1':'0',...(state.camera.focus?{focus:state.camera.focus.map(x=>x.toPrecision(17)).join(',')}:{})});}
function cancelHash(){clearTimeout(hashTimer);hashTimer=null;for(const done of hashWaiters)done();hashWaiters=[];}
function writeHash(){
  return new Promise(done=>{hashWaiters.push(done);clearTimeout(hashTimer);
    const flush=()=>{hashTimer=null;
      // Navigation can precede delivery of its hashchange event.
      if(location.hash!==knownHash){cancelHash();return;}
      const hash=hashForState();
      if(location.hash===hash){cancelHash();return;}
      const delay=lastHashWrite+500-performance.now();
      if(delay>0){hashTimer=setTimeout(flush,delay);return;}
      lastHashWrite=performance.now();
      try{history.replaceState(null,'',hash);window.dispatchEvent(new Event('folds:statechange'));}catch{} // Retry a browser quota refusal.
      if(location.hash===hash){knownHash=hash;cancelHash();}else hashTimer=setTimeout(flush,500);
    };flush();
  });
}
function readHash(){cancelHash();knownHash=location.hash;const s=new URLSearchParams(location.hash.slice(1));const scene=['frond','coil','fork','overfold'].includes(s.get('scene'))?s.get('scene'):(s.has('frame')||s.has('arm')?'frond':'overfold'),pair=s.get('pair')==='mesh'?'mesh':scene==='overfold'&&s.get('pair')==='resolution'?'resolution':'direction',max=maxStep(scene);const number=(key,fallback,lo,hi)=>{const raw=s.get(key);if(raw===null)return fallback;const n=Number(raw);return Number.isFinite(n)?Math.max(lo,Math.min(hi,n)):fallback;};state={scene,pair,variant:s.get('arm')==='b'?'b':'a',step:Math.round(number('frame',defaultStep(scene,pair),0,max)),compare:s.get('compare')==='1',input:['field','material'].includes(s.get('input'))?s.get('input'):'shape',contact:s.get('contact')!=='0',trace:s.get('trace')==='1',camera:{az:orbit(number('az',defaults(scene).az,-Number.MAX_VALUE,Number.MAX_VALUE)),el:number('el',defaults(scene).el,-1.5,1.5),zoom:number('zoom',1,.45,4)}};const focus=(s.get('focus')||'').split(',').map(Number);if(focus.length===6&&focus.every(x=>Number.isFinite(x)&&Math.abs(x)<=1e6)&&[0,1,2].every(k=>focus[k]<=focus[k+3])&&[0,1,2].some(k=>focus[k]<focus[k+3]))state.camera.focus=focus;if(state.scene==='coil'&&state.input==='field')state.contact=true;}
function controls(){const frond=state.scene==='frond';$('pair').options[2].hidden=state.scene!=='overfold';$('question').textContent=frond?'同样多长一点，长在哪里？':state.pair==='direction'?'偏一点，就能绕开吗？':'换一种连边，还会相遇吗？';$('premise').textContent=frond?'目标面积先多 6%，再把 3 个百分点给不同位置。':state.pair==='direction'?'给平片一个局部弯曲偏好。倾斜会推迟相遇，继续卷又如何？':'同一片平带、同一个方向，只换三角形的对角连边。';$('pair-label').hidden=frond;$('pair').value=state.pair;$('condition-label').textContent=frond?'后段长在':state.pair==='direction'?'弯曲方向':'三角连边';const armNames=cases().map(c=>names[c]);for(let i=0;i<2;i++)$('condition').options[i].textContent=armNames[i];$('condition').value=state.variant;$('compare').setAttribute('aria-pressed',String(state.compare));$('compare').textContent=state.compare?'返回单片':innerWidth<=540?'上下对照':'并排对照';$('input').options[1].textContent=frond?'叠看生长场':'标出响应部位';$('input').options[2].textContent=frond?'平片上的生长场':'平片上的曲率方向';$('input').value=state.input;$('contact-label').hidden=frond||state.input==='material';$('contact').disabled=state.input==='material';$('contact').checked=state.contact;$('load').max=maxStep(state.scene);$('load').value=state.step;$('load-label').textContent=state.scene!=='coil'?'目标面积 +'+pct(value()):`曲率 κ = ${value()}`;$('load').setAttribute('aria-valuetext',$('load-label').textContent);$('previous').disabled=state.step===0;$('next').disabled=state.step===maxStep(state.scene);for(const n of ['frond','coil','overfold','fork']){if(state.scene===n)$(n+'-nav').setAttribute('aria-current','page');else $(n+'-nav').removeAttribute('aria-current');}$('stage').classList.toggle('pair',state.compare);$('stage').dataset.scene=state.scene;$('where').hidden=true;$('detail-view').hidden=true;$('meet-view').hidden=state.scene!=='coil'||state.input==='material';$('meet-view').disabled=true;$('trace-label').hidden=true;if(growth.modern(state.scene))growth.controls(state,cases());else{$('pair').options[0].textContent='改变弯曲方向';$('pair').options[1].textContent='改变三角连边';}$('detail-view').disabled=!ready;updatePlay();}
function narrative(){if(growth.modern(state.scene))return growth.narrative(state,frames,index.scales[state.scene]);const frond=state.scene==='frond',v=value();let finding;
  if(frond)finding=v===0?'同一张平片，短基部的位置固定。':v===.04?'第一次非零加载，平片已经长成大起伏。':v===.06?'到 +6% 为止，两条路径完全相同。下一步才改变生长位置。':state.compare?'同样到 +9%：窄边上多了细起伏，宽带主要加深大弯曲。':state.variant==='a'?'大起伏已经长好，再把生长集中到窄边，边上就多了细起伏。':'同样再长 3 个百分点，继续给宽带，主要加深大弯曲。';
  else if(v===0)finding='从平片开始。白点是固定位置，其他顶点可自由改变 XYZ。';
  else if(state.pair==='direction')finding=v===9?'κ = 9：沿长轴已激活 4 对排斥，倾斜路径是 0 对。':v>=11?'倾斜路径到 κ = 11 也相遇了。沿长轴只算到 9，后续留空。':v===10?'倾斜路径继续弯曲；沿长轴在 κ = 10 没有保存帧。':'局部曲率偏好让平片逐步卷回。相遇数读取当前实际帧。';
  else finding=v===13?'κ = 13：原连边激活 12 对，反向连边 3 对。细节明显依赖离散连边。':'同一曲率偏好、同一固定位置。观察当前两种连边如何卷回。';
  $('finding').textContent=finding;
  const field=frond&&state.input!=='shape';$('legend').classList.toggle('field',field);
  $('legend').textContent=frond?(field?`金色 = 累积自然长度 λ，1—${index?.lambdaMax.toFixed(3)||'…'}，两臂统一色标；不是新增 3% 的分配。`:'白色短弧 = 只固定位置；起伏与细边由求解形成。'):(state.input==='material'?'金色线段 = 材料平面内的曲率方向 α（线长示意）；自然长度 λ = 1。':(state.contact||state.input==='field')?'金色面 = 数值排斥已激活；连线两端 = 远处最近材料点。':'自然曲率是指定输入；三维卷形与相遇部位由求解形成。');
}
function evidence(){if(growth.modern(state.scene))return growth.evidence(state,frames);const box=$('frame-evidence');box.replaceChildren();for(let i=0;i<frames.length;i++){const f=frames[i],a=document.createElement('article'),h=document.createElement('h2');h.textContent=names[f.case||f.rec.case];a.append(h);if(f.missing){const p=document.createElement('p');p.textContent=`κ = ${f.value}：${f.reason}，不借用其他帧。`;a.append(p);box.append(a);continue;}const r=f.rec,dl=document.createElement('dl');const rows=[['原始身份',`${r.scene}/${r.case} · frame ${r.frame} · state ${r.state}`],['实际载荷',r.scene==='frond'?`q = ${r.value}，目标面积 ${r.target_area.toPrecision(12)} / 初始 ${r.reference_area.toPrecision(12)}`:`κ = ${r.value}，α = ${f.config.sheet.angle} rad，λ = 1`],['力与退出',`自由梯度∞ ${fnum(r.force)}；${r.exit}`],['总能量',fnum(r.energy)],['稳定性','非平面 Hessian 未计算，not_assessed'],['网格',`${f.positions.length/3} 个原顶点 / ${f.faces.length/3} 个原三角面`]];
    if(r.scene==='frond'){rows.push(['输入场',`gb = ${fnum(r.g_broad)}，ge = ${fnum(r.g_edge)}；宽带 .28，窄带 .045`],['静态几何',`${r.geometry.status}，只覆盖当前零厚度表面`],['SciPy success',String(r.success)]);if(r.planarMinimum!==null)rows.push(['平面失稳判断',`首次非零 q = .04 的最低高度曲率 ${fnum(r.planarMinimum)} < 0；不定位精确临界点`]);}
    else rows.push(['实际响应',`${r.contact.active_pairs} 对；接触 XYZ 力范数 ${fnum(r.contact.force_norm)}`],['全局最小间隙',`${r.geometry.minimum.distance.toPrecision(10)}（无共有顶点面对）`],['远处最小间隙',`${r.geometry.remote_minimum.distance.toPrecision(10)}（材料顶点间最小距离 > .30）`],['数值阈值','硬保护 .002；软排斥 .018；物理厚度未定义'],['响应面 ID',r.geometry.active.flatMap(v=>v.face_pair).filter((v,i,a)=>a.indexOf(v)===i).sort((a,b)=>a-b).join(', ')||'无']);
    for(const [k,v]of rows){const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=k;dd.textContent=v;dl.append(dt,dd);}a.append(dl);const links=document.createElement('div');links.className='links';for(const path of Object.keys(f.sources)){const link=document.createElement('a');link.href='../../'+path;link.textContent=path.split('/').at(-1);links.append(link);}a.append(links);box.append(a);}
}
function sceneEvidence(){
  if(growth.modern(state.scene))return growth.sceneEvidence(state);
  $('assumptions').innerHTML=state.scene==='frond'?'<h2>指定的，与长出来的</h2><p>指定偏斜的开放扇叶、短基部位置、材料带宽、等向自然长度 λ 与弯曲刚度。没有指定褶数、三维轮廓或边缘波。基部只约束位置，不夹持法向。main 与 spread 共享网格、固定位置、κ、总目标面积与实际初始扰动；+6% 之后的生长分配不同。</p><p>+4% 的平面平衡有负高度曲率，支持这里的失稳判断，不代表精确临界载荷。微小扰动选择了一条可下降支路，并不证明唯一形态。所有非平面帧只验证一阶力容差，稳定性未评估。</p><p>这里只展示 q = 0/.04/.06/.09。主臂 .12 未获投影证书，unknown 不等于已自交。静态无交不推论两帧之间的运动无交；没有接触响应。尖细折痕、峰数与微观卷曲半径尚未证明网格无关。</p>':'<h2>局部偏好，与材料相遇</h2><p>这条规则指定自然曲率方向与幅值 κ，初始长 1、宽 .16，自然长度 λ = 1。三个非共线材料点固定位置，其余 XYZ 自由。κ 是加载参数，不是扇叶的 q，也不是材料生长率。</p><p>金色是软数值排斥实际激活的面，不是物理接触压强。全局间隙测全部无共有顶点面对，远处另限材料顶点最小距离 > .30；求解器响应没有这个远处筛选。正间隙不是厚度，.002 和 .018 也不是厚度。</p><p>接受的求解段有数值路径保护，但本页仅重放加载帧，不展示优化轨迹或接触动力学。非平面稳定性未评估，不声称连续薄壳或真实材料预测。方向、加载与连边会改变细节；沿长轴只算到 κ = 9，后续留空。关闭响应的路径曾停机，失败仅作诊断，不上传失败形态。</p>';
  $('recompute').textContent=state.scene==='frond'?'OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.frond.study --only main --out /tmp/frond-grow-main\nOPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.frond.study --only spread --out /tmp/frond-grow-spread':'OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.coil.suite --out /tmp/coil-grow-recompute';
}
// A group has ONE hull across both arms, all qualified frames and material input.
// Only explicit orbit/zoom or layout changes alter this projection, never time.
function fit(){
  const group=state.scene==='coil'||state.scene==='overfold'&&state.pair==='resolution'?state.pair:state.scene,b=index.bounds[group+'/all'];
  if(!b||!viewHull)throw Error('缺少共同相机轮廓');
  let bounds=b,points=viewHull;
  if(state.camera.focus){const f=state.camera.focus;bounds=[f.slice(0,3),f.slice(3)];points=Float64Array.from(Array.from({length:8},(_,i)=>[f[i&1?3:0],f[i&2?4:1],f[i&4?5:2]]).flat());}
  const base=bounds[0].map((x,i)=>(x+bounds[1][i])/2),rot=rotation(state.camera),lo=[Infinity,Infinity],hi=[-Infinity,-Infinity];
  for(let j=0;j<points.length;j+=3){const p=[points[j]-base[0],points[j+1]-base[1],points[j+2]-base[2]];for(let axis=0;axis<2;axis++){const v=rot[axis]*p[0]+rot[3+axis]*p[1]+rot[6+axis]*p[2];lo[axis]=Math.min(lo[axis],v);hi[axis]=Math.max(hi[axis],v);}}
  const midpoint=lo.map((v,i)=>(v+hi[i])/2),center=base.map((v,k)=>v+rot[k*3]*midpoint[0]+rot[k*3+1]*midpoint[1]);
  const width=$('surface').clientWidth,height=$('surface').clientHeight,stack=state.compare&&innerWidth<=540,gap=innerWidth<=540?12:24;
  // Labels and the gesture hint have their own lanes, outside every GPU viewport.
  const paneHeight=stack?Math.floor((height-20-gap)/2):height-20,w=state.compare&&!stack?Math.floor((width-gap)/2):width,h=paneHeight-28;
  $('stage').style.setProperty('--pane-height',paneHeight+'px');
  const rects=Array.from({length:state.compare?2:1},(_,i)=>({x:state.compare&&!stack?i*(w+gap):0,y:28+(stack?i*(paneHeight+gap):0),w,h}));
  const halfHeight=Math.max((hi[1]-lo[1])/2,(hi[0]-lo[0])*h/w/2,.02)*1.1;
  return {center,halfHeight,rects};
}
function draw(){
  drawnKey=null;$('compare').textContent=state.compare?'返回单片':innerWidth<=540?'上下对照':'并排对照';if(!renderer)return;renderer.clear();if(!request)return;
  require(request.key===target(),'绘制目标已改变');checkFrames(request.slots,frames);
  const {center,halfHeight,rects}=fit();
  for(let i=0;i<frames.length;i++){const f=frames[i];if(!f.missing)renderer.draw(f,rects[i],state.camera,{slot:i,center,halfHeight,input:state.input,contacts:state.contact||state.input==='field',trace:state.trace,detail:state.scene==='overfold'&&state.pair==='resolution',lambdaMax:index.scales?.[state.scene]||index.lambdaMax});}
  renderer.gl.finish();if(renderer.gl.getError()!==renderer.gl.NO_ERROR)throw Error('图形上传或绘制失败，请重试');
  checkUploads(request.slots,renderer.uploads);drawnKey=request.key;
}
async function refresh(){
  cancelHash();const ticket=++epoch,intent=requested(),key=intent.key;
  ready=false;$('meet-view').disabled=true;$('detail-view').disabled=true;$('frame-view').disabled=true;drawnKey=null;request=null;error=null;frames=[];viewHull=null;$('surface').style.visibility='hidden';controls();sceneEvidence();writeHash();$('stage').setAttribute('aria-busy','true');$('loading').hidden=false;$('failure').hidden=true;
  for(const id of ['label-a','label-b'])$(id).textContent='';for(const id of ['missing-a','missing-b'])$(id).hidden=true;renderer?.clear();$('frame-evidence').replaceChildren();$('finding').textContent='读取当前条件的实际帧…';$('legend').textContent='';
  try{
    if(!renderer)renderer=new Renderer($('surface'));
    const idx=await library.index();
    const [loaded,hull]=await Promise.all([Promise.all(intent.slots.map(e=>library.frame(e.scene,e.case,e.value))),library.hull(intent.hull)]);
    if(ticket!==epoch||target()!==key)return false;
    checkFrames(intent.slots,loaded);index=idx;frames=loaded;request=intent;viewHull=hull;draw();
    for(let i=0;i<2;i++){const f=frames[i],label=$(i?'label-b':'label-a');label.hidden=!f;if(f){label.textContent=`${state.scene==='overfold'&&state.pair==='resolution'&&intent.slots[i].case==='narrow'?'窄边 · 96×28':names[intent.slots[i].case]}${state.compare?' · 同相机 / 同尺度':''}`;const missing=$(i?'missing-b':'missing-a');missing.hidden=!f.missing;if(f.missing)missing.textContent=`${names[f.case]}\nκ = ${f.value} 未保存\n这里留空`;}}
    narrative();evidence();await new Promise(requestAnimationFrame);if(ticket!==epoch||target()!==key)return false;
    draw();$('surface').style.visibility='visible';$('loading').hidden=true;await new Promise(requestAnimationFrame);if(ticket!==epoch||target()!==key)return false;
    checkFrames(intent.slots,frames);checkUploads(intent.slots,renderer.uploads);require(drawnKey===key,'当前帧尚未绘制');
    await writeHash();if(ticket!==epoch||target()!==key)return false;
    ready=true;$('meet-view').disabled=!frames.some(f=>!f.missing);$('detail-view').disabled=false;$('frame-view').disabled=!frames.some(f=>!f.missing);$('loading').hidden=true;$('stage').setAttribute('aria-busy','false');if(playing)schedule();return true;
  }catch(e){if(ticket!==epoch)return false;fail(e);return false;}
}
function fail(e){for(const id of ['missing-a','missing-b','label-a','label-b'])$(id).hidden=true;$('surface').style.visibility='hidden';ready=false;$('meet-view').disabled=true;$('detail-view').disabled=true;$('frame-view').disabled=true;drawnKey=null;request=null;frames=[];$('frame-evidence').replaceChildren();try{renderer?.clear();}catch{}stop();error=e.message;$('loading').hidden=true;$('failure').hidden=false;$('error-text').textContent=error;$('stage').setAttribute('aria-busy','false');$('finding').textContent='这一步读取或绘制失败，尚未显示形态。';}
function safeDraw(){try{draw();}catch(e){++epoch;fail(e);}}
function schedule(){clearTimeout(timer);if(!playing)return;timer=setTimeout(async()=>{if(!playing)return;const max=maxStep(state.scene);if(state.step>=max){stop();return;}state.step++;await refresh();},1100);}
function change(fn){stop();fn();return refresh();}
$('play').onclick=async()=>{if(playing){stop();return;}playing=true;const max=maxStep(state.scene);if(!hasPlayed||state.step>=max)state.step=0;hasPlayed=true;updatePlay();if(ready&&drawnKey===target())schedule();else await refresh();};
$('restart').onclick=()=>{stop();hasPlayed=true;playing=true;state.step=0;return refresh();};
$('previous').onclick=()=>change(()=>state.step=Math.max(0,state.step-1));$('next').onclick=()=>change(()=>state.step=Math.min(maxStep(state.scene),state.step+1));$('load').oninput=e=>change(()=>state.step=Number(e.target.value));$('condition').onchange=e=>change(()=>state.variant=e.target.value);$('pair').onchange=e=>change(()=>{hasPlayed=false;state.pair=e.target.value;delete state.camera.focus;state.variant='a';state.step=defaultStep(state.scene,state.pair);});$('compare').onclick=()=>change(()=>state.compare=!state.compare);$('input').onchange=e=>change(()=>{state.input=e.target.value;if(state.scene==='coil'&&state.input==='field')state.contact=true;});$('contact').onchange=e=>change(()=>{state.contact=e.target.checked;if(!state.contact&&state.input==='field')state.input='shape';});$('retry').onclick=()=>{library.reset();return refresh();};
for(const scene of ['frond','coil','overfold','fork'])$(scene+'-nav').onclick=()=>change(()=>{hasPlayed=false;state={...state,scene,pair:'direction',variant:'a',step:defaultStep(scene,'direction'),trace:false,input:'shape',camera:defaults(scene)};});
$('trace').onchange=e=>change(()=>state.trace=e.target.checked);
$('detail-view').onclick=()=>{
  if(!ready||drawnKey!==target())return;
  if(state.scene==='overfold'&&state.pair==='resolution'){state.camera={az:2.1,el:.30,zoom:1,focus:[...index.resolutionDetail.focus]};cameraChanged();return;}
  const ref=frames.find(f=>!f.missing);if(!ref)return;
  const ids=state.scene==='fork'?ref.mesh.trace:ref.rec.geometry.max_angle_pair.flatMap(id=>Array.from(ref.faces.slice(3*id,3*id+3)));
  const x=ids.reduce((a,id)=>[a[0]+ref.flat[3*id]/ids.length,a[1]+ref.flat[3*id+1]/ids.length],[0,0]);
  const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
  for(const f of frames)if(!f.missing){
   const traceAngles=new Set(state.scene==='fork'?f.mesh.trace.map(id=>f.mesh.angles[id]):[]);
   for(let id=0;id<f.flat.length/3;id++){
    const use=state.scene==='fork'?Math.hypot(f.flat[3*id],f.flat[3*id+1])>.72&&traceAngles.has(f.mesh.angles[id]):Math.hypot(f.flat[3*id]-x[0],f.flat[3*id+1]-x[1])<.23;
    if(use){const p=state.input==='material'?f.flat:f.positions;for(let k=0;k<3;k++){lo[k]=Math.min(lo[k],p[3*id+k]);hi[k]=Math.max(hi[k],p[3*id+k]);}}
   }
  }
  if(lo.every(Number.isFinite)){state.camera.focus=[...lo,...hi];state.camera.zoom=1;cameraChanged();}
};
$('meet-view').onclick=()=>{
  if(!ready||drawnKey!==target())return;
  const ref=frames.find(f=>!f.missing);if(!ref)return;
  const center=ref.rec.geometry.remote_minimum.xyz[0],lo=center.map(v=>v-.11),hi=center.map(v=>v+.11);
  state.camera.focus=[...lo,...hi];state.camera.zoom=1;cameraChanged();
};
function cameraChanged(){state.camera.az=orbit(state.camera.az);safeDraw();writeHash();}
$('frame-view').onclick=()=>{
  if(!ready||drawnKey!==target())return;
  const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
  for(const f of frames)if(!f.missing){const p=state.input==='material'?f.flat:f.positions;for(let j=0;j<p.length;j+=3)for(let k=0;k<3;k++){lo[k]=Math.min(lo[k],p[j+k]);hi[k]=Math.max(hi[k],p[j+k]);}}
  if(!lo.every(Number.isFinite))return;
  // An explicit, serialized material-space box. Time and arm changes never refit it.
  state.camera.focus=[...lo,...hi];state.camera.zoom=1;cameraChanged();
};
$('reset').onclick=()=>{state.camera=defaults(state.scene);cameraChanged();};$('zoom-in').onclick=()=>{state.camera.zoom=Math.min(4,state.camera.zoom*1.2);cameraChanged();};$('zoom-out').onclick=()=>{state.camera.zoom=Math.max(.45,state.camera.zoom/1.2);cameraChanged();};
const canvas=$('surface'),pointers=new Map();let gesture;
canvas.onpointerdown=e=>{canvas.setPointerCapture(e.pointerId);pointers.set(e.pointerId,[e.clientX,e.clientY]);gesture=null;};
canvas.onpointermove=e=>{if(!pointers.has(e.pointerId))return;const previous=pointers.get(e.pointerId);pointers.set(e.pointerId,[e.clientX,e.clientY]);if(pointers.size===1){state.camera.az-=(e.clientX-previous[0])*.009;state.camera.el=Math.max(-1.5,Math.min(1.5,state.camera.el+(e.clientY-previous[1])*.009));}else{const [a,b]=[...pointers.values()],distance=Math.hypot(a[0]-b[0],a[1]-b[1]);if(gesture)state.camera.zoom=Math.max(.45,Math.min(4,state.camera.zoom*distance/gesture));gesture=distance;}cameraChanged();};
for(const name of ['onpointerup','onpointercancel','onlostpointercapture'])canvas[name]=e=>{pointers.delete(e.pointerId);gesture=null;};
canvas.addEventListener('wheel',e=>{e.preventDefault();state.camera.zoom=Math.max(.45,Math.min(4,state.camera.zoom*Math.exp(-e.deltaY*.001)));cameraChanged();},{passive:false});
canvas.onkeydown=e=>{if(e.key==='Home')state.camera=defaults(state.scene);else if(['ArrowLeft','ArrowRight'].includes(e.key))state.camera.az+=(e.key==='ArrowLeft'?1:-1)*.1;else if(['ArrowUp','ArrowDown'].includes(e.key))state.camera.el=Math.max(-1.5,Math.min(1.5,state.camera.el+(e.key==='ArrowUp'?1:-1)*.1));else return;e.preventDefault();cameraChanged();};
window.addEventListener('hashchange',()=>{cancelHash();stop();hasPlayed=false;readHash();refresh();});new ResizeObserver(()=>safeDraw()).observe(canvas);
canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();++epoch;renderer=null;fail(Error('图形上下文丢失，请重试'));});canvas.addEventListener('webglcontextrestored',()=>refresh());
window.grow={snapshot:()=>({state:structuredClone(state),ready:ready&&location.hash===hashForState()&&drawnKey===target()&&!error&&$('stage').getAttribute('aria-busy')==='false'&&$('surface').style.visibility==='visible',drawnKey,target:target(),playing,error,frames:frames.map(f=>f.missing?f:{rec:f.rec,positions:[...f.positions],faces:[...f.faces],flat:[...f.flat],lambda:[...f.lambda],fixed:f.fixed}),uploads:renderer?.uploads||[]})};
readHash();refresh();
