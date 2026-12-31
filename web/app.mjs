import {createStudy,loadMetadata,loadScene,STABILITY_IDS,BETAS,GROWTH,EAR_PRESETS,ringID,getFrame,pointAt,visibleMode,ATTACHMENT_CASES,attachmentID,availableSeeds,nextSeed,formatNumber,stabilityCase,stabilityFrame} from './model.mjs';
import {patchEvidence,renderLocalEvidence,edgeEvidence,edgeFinding,edgeSpectrum,EDGE_SCENARIOS} from './evidence.mjs';
import {PRESENTATION,isExperiment,sceneIDs,targetLoads,normalizeTarget,moveTarget,targetAngles} from './target.mjs';
import {SurfaceRenderer,DEFAULT_CAMERA} from './render.mjs';

const $=id=>document.getElementById(id);
const escape=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=formatNumber, sci=n=>n==null?'—':Number(n).toExponential(3);
const ringLike=()=>['ring','edge'].includes(state.view);
const DEFAULT={stabilityID:'map-b50u-s7',view:'ring',scenario:'seeds',beta:.00005,seed:19,g:.18,point:0,az:DEFAULT_CAMERA.az,el:DEFAULT_CAMERA.el,zoom:1,input:false,growth:false,boundary:false,fixedRange:'05',growthRegion:'10',diagonal:'alternating',control:'primary',source:'selected'};
const RING_SCENARIOS={seeds:'同条件，再长一次',step:'同种子，改变加载步长',flat:'原型近乎平坦的停机反例',stability:'局部稳定性：源帧 / 驻点修正'};
const EAR_SCENARIOS={area:'等目标面积，窄带 / 宽带',attachment:'扩大附着：联合干预',mirror:'扩大附着：独立镜像',repeat:'扩大附着：seed 7 / 43',failure:'失败源帧 / 同载荷重启',refined:'窄带细化：有效末帧缺失',custom:'自选真实历史'};
const EAR_QUESTIONS={area:'总目标面积相同，形状就一样吗？',attachment:'扩大附着，改变了哪些输入？',mirror:'反过来扰动，开口也会反过来吗？',repeat:'换个初始扰动，会到相近形状吗？',failure:'同一载荷，重启能通过验收吗？',refined:'细化网格后，能到同一载荷吗？',custom:'两条保存历程，差别来自哪里？'};
let study=createStudy(),target,state,frames=[],loads=[],renderer,mapRenderer,mapFrames=[],attachmentRenderer,attachmentFrames=[],playing=false,playbackMode='replay',timer=null;
let pageView=null,lastControl=null;
const controlSelector='button,input,select,canvas,svg,a,summary,label';
const pressedControls=new Map();let pointerEpoch=0;
let gestureSpace=null;
let revision=0,navigation={status:'loading',revision:0},metadataReady=false;
const active=()=>Boolean(state&&state.view===target.view);
const hasMetadata=s=>['about','nature'].includes(s.view)||(['ring','map'].includes(s.view)?Boolean(study.ring):s.view==='edge'?Boolean(study.edge):s.view==='ear'?study.earCatalog.size>0:study.attachmentCatalog.size>0&&Boolean(study.attachmentComparison));
let chartScale={min:-.5,max:.5,thetaMax:Math.PI*2};
let selectedPoints=[],pointAngles=[];
const requestedAngle=()=>state.point*(ringLike()?2*Math.PI:Math.PI);
function selectPoints(){selectedPoints=frames.map(f=>f?pointAt(f,requestedAngle()):null);}
function syncPointSlider(){const angle=target.point*(['ring','edge'].includes(target.view)?2*Math.PI:Math.PI);let nearest=0;for(let i=1;i<pointAngles.length;i++)if(Math.abs(pointAngles[i]-angle)<Math.abs(pointAngles[nearest]-angle))nearest=i;$('point').value=nearest;}

function readState(){
  const p=new URLSearchParams(location.hash.slice(1)),s={...DEFAULT};
  if(['ring','edge','ear','attachment','map','about','nature'].includes(p.get('view')))s.view=p.get('view');
  if(['ear','attachment'].includes(s.view)){s.scenario='area';s.g=.4;}
  for(const [k,values]of Object.entries({fixedRange:['05','10'],growthRegion:['05','10'],diagonal:['alternating','backward'],control:['primary','seed43','mirror'],source:['selected','original']}))if(values.includes(p.get(k)))s[k]=p.get(k);
  if(s.view==='edge'){s.scenario='mixed';s.g=.06;}
  if(STABILITY_IDS.includes(p.get('stabilityID')))s.stabilityID=p.get('stabilityID');
  const scenarios=s.view==='edge'?EDGE_SCENARIOS:s.view==='ear'?EAR_SCENARIOS:RING_SCENARIOS;
  if(p.get('scenario') in scenarios)s.scenario=p.get('scenario');
  for(const k of ['beta','seed','g','point','az','el','zoom'])if(p.has(k)&&Number.isFinite(Number(p.get(k))))s[k]=Number(p.get(k));
  if(!BETAS.includes(s.beta))s.beta=DEFAULT.beta;
  if(![7,19,41].includes(s.seed))s.seed=19;
  s.point=Math.max(0,Math.min(1,s.point));s.zoom=Math.max(.65,Math.min(1.7,s.zoom));s.el=Math.max(-1.4,Math.min(1.4,s.el));
  for(const k of ['input','growth','boundary'])s[k]=p.get(k)==='1';
  for(const k of ['earA','earB'])if(p.get(k))s[k]=p.get(k);
  return s;
}
function writeHash(){
  const p=new URLSearchParams();
  for(const [k,v]of Object.entries(target))if(v!==undefined)p.set(k,typeof v==='boolean'?(v?'1':'0'):String(v));
  history.replaceState(null,'',`#${p}`);
  window.dispatchEvent(new Event('folds:statechange'));
  if(navigation.status==='ready')navigation.hash=location.hash;
}
function ids(value=state){return sceneIDs(study,value);}
function camera(){return {az:state.az,el:state.el,zoom:state.zoom};}
// Option identity belongs to the operation domain, not the arrival of a frame.
// An unchanged domain must not disturb a native select's unfinished interaction.
function options(select,values,selected){
  const wanted=values.map(([value,label])=>[String(value),label]);
  if(select.options.length!==wanted.length||wanted.some(([v,l],i)=>select.options[i].value!==v||select.options[i].textContent!==l)){
    const existing=new Map(Array.from(select.options,o=>[o.value,o]));
    wanted.forEach(([value,label],i)=>{
      const option=existing.get(value)||new Option(label,value);existing.delete(value);
      if(option.textContent!==label)option.textContent=label;
      if(select.options[i]!==option)select.insertBefore(option,select.options[i]||null);
    });
    existing.forEach(o=>o.remove());
  }
  if(select.value!==String(selected))select.value=String(selected);
}
function setPlayback(mode){playbackMode=mode;playing=mode==='playing';$('play').textContent=mode==='playing'?'暂停':mode==='paused'?'继续播放':'重放预计算帧';}
function stop(mode='replay'){clearTimeout(timer);timer=null;setPlayback(mode);}
function ensureEarControls(){
  if($('ear-a'))return;
  for(const [key,text]of [['ear-a','左侧历史'],['ear-b','右侧历史']]){
    const label=document.createElement('label');label.id=`${key}-label`;label.textContent=text+' ';
    const select=document.createElement('select');select.id=key;select.setAttribute('aria-label',text);label.append(select);document.querySelector('.toolbar').append(label);
    select.onchange=()=>{requestChange({[key==='ear-a'?'earA':'earB']:select.value,scenario:'custom'});};
  }
}
function syncControls(){
  if(!metadataReady)return;
  const kind=target.view==='ear'?'ear':target.view==='attachment'?'attachment':target.view==='edge'?'edge':'ring';ensureEarControls();
  const attachment=kind==='attachment';
  $('canvas-fallback').querySelector('a').href=kind==='edge'?'../experiments/edge/data/v1/figures/surfaces.png':attachment?'../experiments/attachment/figures/factorial.png':kind==='ear'?'../experiments/ear/figures/histories.png':'../experiments/ring/data/v1/figures/seeds.png';
  $('attachment-controls').hidden=$('attachment-detail').hidden=!attachment;
  $('scenario').parentElement.hidden=attachment;
  for(const k of ['fixedRange','growthRegion','diagonal','control','source'])$( {'fixedRange':'fixed-range','growthRegion':'growth-region'}[k]||k).value=target[k];
  $('control').disabled=target.diagonal==='backward';
  if(attachment)syncAttachmentSelection();
  document.querySelectorAll('nav a').forEach(a=>{if(a.dataset.view===target.view)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');});
  $('experiment').hidden=!['ring','edge','ear','attachment'].includes(target.view);$('map-view').hidden=target.view!=='map';$('about-view').hidden=target.view!=='about';$('nature-view').hidden=target.view!=='nature';
  $('stability-control').hidden=!(kind==='ring'&&target.scenario==='stability');
  options($('stability-id'),STABILITY_IDS.map(id=>[id,id]),target.stabilityID);
  $('edge-detail').hidden=target.view!=='edge';
  if(target.view==='map')return;if(['about','nature'].includes(target.view))return;
  options($('scenario'),Object.entries(kind==='edge'?EDGE_SCENARIOS:kind==='ear'?EAR_SCENARIOS:RING_SCENARIOS),target.scenario);
  const betaValues=target.scenario==='flat'?[.00005,.0002,.0008]:BETAS;
  options($('beta'),betaValues.map(b=>[b,b.toFixed(b<.0001?5:4)]),target.beta);
  options($('seed'),[7,19,41].map(s=>[s,`seed ${s}`]),target.seed);
  $('beta-label').hidden=kind!=='ring'||target.scenario==='stability';$('seed-label').hidden=kind!=='ring'||target.scenario!=='seeds';$('beta').disabled=target.scenario==='step';
  $('ear-a-label').hidden=$('ear-b-label').hidden=kind!=='ear'||target.scenario!=='custom';
  if(kind==='ear'){
    const current=ids(target);options($('ear-a'),[...study.earCatalog.keys()].sort().map(id=>[id,earName(id)]),current[0]);options($('ear-b'),[...study.earCatalog.keys()].sort().map(id=>[id,earName(id)]),current[1]);
  }
  initChartLayout();
  $('growth-key').hidden=!active()||!target.growth;$('input-note').hidden=!active()||!target.input;
  loads=targetLoads(study,target);
  for(const id of ['play','prev','next','load'])$(id).hidden=target.scenario==='stability';
  $('load').max=loads.length-1;
  $('load').value=loads.indexOf(target.g);$('load-value').textContent=`${kind==='edge'?(target.scenario==='fixedg'?'g':'q'):kind!=='ring'?'q':'g'} = ${fmt(target.g,3)} · ${loads.indexOf(target.g)+1}/${loads.length}`;
  $('prev').disabled=loads.indexOf(target.g)<=0;$('next').disabled=loads.indexOf(target.g)>=loads.length-1;
  pointAngles=targetAngles(study,target);$('point').max=pointAngles.length-1;syncPointSlider();
  const seeds=availableSeeds(study,target.beta).filter(s=>s!==7);
  $('again').hidden=kind!=='ring'||target.scenario!=='seeds';$('again').disabled=seeds.length===0;
  $('again').title=seeds.length===0?'这一 β 只采样了 seed 7，没有其他预计算种子':'切换右侧已预计算的扰动种子';
  const question=kind==='edge'?'把生长挤到边缘，会留下更细的起伏吗？':target.scenario==='stability'?'小梯度之后，还能往下走吗？':attachment?'钉住更多，还是换个地方长？':kind==='ear'?EAR_QUESTIONS[target.scenario]:target.scenario==='step'?'换一种步伐，会走到同一个形状吗？':target.scenario==='flat'?'看起来很平，就真的不会起皱吗？':'同一圈边缘再长一次，褶数会一样吗？';
  $('question').innerHTML=escape(question).replace('，','，<br class="phone-break">');
  for(const k of ['input','growth','boundary'])$(k).checked=target[k];
}
function earName(id){
  const t=study.earCatalog.get(id);if(!t)return id;
  const c=t.config,parts=[c.width===.08?'窄带':'宽带',`seed ${c.seed}`];
  if(c.attachment===.5)parts.push('扩大附着');if(c.mirror===-1)parts.push('镜像');
  if(c.n!==40)parts.push(`${c.n}×${c.m}`);if(c.diagonal!=='alternating')parts.push(c.diagonal);
  if(t.provenance?.source_case||id.startsWith('continuations-')||id.startsWith('intervention-continuations-'))parts.push('重启');else parts.push('原始');
  return parts.join(' · ');
}
function sampleName(id,kind){if(kind==='edge'){const r=study.edge.index.runs.find(r=>r.id===id);return `${id} · p=${r.config.p} · β=${r.config.beta}`;}if(state.scenario==='stability')return `${id} · ${id===currentStabilityFinalID()?'驻点修正后':'源帧'}`;if(kind==='attachment'){const t=study.attachment.get(id);return `${id.split('/')[1]} · ${t?.provenance?.source_case?'同载荷重启':'原始'} · seed ${t?.config.seed}${t?.config.mirror===-1?' · 独立镜像':''}`;}if(kind==='ear')return earName(id);const r=study.ring.index.runs.find(r=>r.id===id);if(!r)return `seed ${state.seed} · 未采样`;return `${r.group==='legacy'?'原型加载':id==='sensitivity-halfstep'?'细步 Δg=.015':'逐步加载 · 当前步扰动'} · seed ${r.seed}`;}
function currentStabilityFinalID(){return state.stabilityID+'/final';}
function update(){
  if(!isExperiment(state)){if(state.view==='map')buildMap();return;}
  const kind=state.view,currentIDs=ids();frames=currentIDs.map(id=>getFrame(study,kind,id,state.g));
  if(state.scenario==='stability')frames=['source','final'].map(stage=>stabilityFrame(study,state.stabilityID,stage));
  frames.forEach((f,i)=>{
    const el=$(i?'specimen-b':'specimen-a');el.querySelector('.sample-name').textContent=sampleName(frames[i]?.stabilityStage?frames[i].id:currentIDs[i],kind)+(f&&kind==='ear'?` · w=${f.config.width} / a=${f.config.attachment}`:'');
    if(!f){el.querySelector('.metrics').innerHTML='<span>— 这个条件没有保存帧，未插值补齐</span>';return;}
    const invalid=f.valid?'':'<span class="invalid">未通过验收 · 仅供诊断</span>';
    if(ringLike())el.querySelector('.metrics').innerHTML=`<span><strong>${visibleMode(f)??'—'}</strong>${visibleMode(f)==null?'近乎平坦':'最显著波动 · 主模态 k'}</span><span>高度起伏 RMS <strong>${fmt(f.status.rim_rms,4)}</strong></span>${invalid}`;
    else{const o=f.status.ear_observation,shape=background(f);el.querySelector('.metrics').innerHTML=`<span><strong>${shape}</strong>二次背景</span><span>外弧残差 <strong>${fmt(o.rim_residual_rms,4)}</strong></span>${invalid}`;}
  });
  $('finding').textContent=finding();
  $('load-caption').textContent=state.scenario==='stability'?'固定 g=.18，A 是归档源帧，B 是同一载荷下进一步松弛 / Newton 驻点修正后的实际坐标。二者不是生长的相邻时刻，不插值、不播放中间态。':kind==='edge'?`只重放实际保存帧；${state.scenario==='fixedg'?'g 是外缘对数自然伸长；两片总目标面积不同':'q 是离散总目标自然面积增量；同网格同 q 才是等面积'}。长度单位为初始外半径 1，β 无物理厚度标定。`: `只重放已保存的预计算帧，不在线求解；载荷不是物理时间。${state.scenario==='step'?'此条显示两条路径的实际载荷并集；空缺处留白。':kind!=='ring'?'β=.0002；q 是目标自然面积相对初始面积的增量。目标面积不等于实际面积；长度读数以初始横向半径 1 为单位，面积为其平方。':`g 表示外缘想多长：当前自然长度倍率 exp(g)=${fmt(Math.exp(state.g),4)}，即想多长 ${fmt(Math.expm1(state.g)*100,2)}%；实际长度由求解决定。高度起伏 RMS 是外缘偏离平均高度的均方根，单位为初始外半径 1。β 是离散弯曲参数。`}`;
  $('growth-key').hidden=!state.growth;
  $('input-note').hidden=!state.input;
  $('rim-title').textContent=!ringLike()?'沿椭圆外弧，追踪同一材料点':'沿外缘，找同一个材料点';
  $('rim-help').textContent=`${!ringLike()?'曲线为原始实验室 z，不是去刚体姿态后的杯深；外弧不是全部自由边。':'曲线保留实际平均高度，没有相位对齐。'}移动曲线或下方滑杆，曲面材料点同步亮起。`;
  selectPoints();
  drawChart();drawStage();renderAttachment();renderEvidence();renderLocalEvidence(study,frames,$('local-evidence'));if(kind==='edge')patchEvidence($('edge-detail'),edgeSpectrum(frames));
}
function background(f){const o=f.status.ear_observation;return f.rim.rms<.001&&o.rim_residual_rms<.001?'近乎平坦':o.bowl_same_sign?'同向背景候选':o.quadratic_eigenvalues[0]*o.quadratic_eigenvalues[1]<0?'鞍形':'未判定';}
function finding(){
  const [a,b]=frames;
  if(state.view==='edge')return edgeFinding(frames,state);
  if(state.scenario==='stability')return '固定同一载荷，比较实际修正前后；最低谱的结论随坐标身份走。三波软方向的正号仍低于经验分辨尺度。';
  if(!a||!b)return (state.view==='ring'&&state.scenario==='seeds'&&availableSeeds(study,state.beta).length===1?'这一 β 只计算了 seed7，当前只有一个样本，不能检验独立重复。':'')+'这一条件的对照样本缺失。已保存的一片仍可旋转、追踪和回读。';
  if(!a.valid||!b.valid)return '保留失败现场：未通过力或几何验收的帧，只用于诊断，不能作为有效平衡。';
  if(state.view==='attachment')return (ids()[0]===ids()[1]?'当前两侧是同一个保存样本，不构成独立重复。':'')+attachmentFinding();
  if(ids()[0]===ids()[1])return '当前两侧是同一个保存样本，不构成独立重复。可自选相同样本，但不能据此判断重复性。';
  if(a.g===0&&b.g===0)return '当前 q / g = 0：两片都是初始平片，还没有施加生长。后续结论需切到对应载荷。';
  if(state.view==='ear'){
    if(state.scenario==='area')return `当前 q=${fmt(state.g,2)}，总目标面积相同、生长分配不同。A 为${background(a)}，B 为${background(b)}；背景和外弧起伏分开看。`;
    if(state.scenario==='mirror')return a.status.ear_observation.bowl_same_sign&&b.status.ear_observation.bowl_same_sign?'当前帧为独立求解的同向背景候选，开口随扰动反向。当前对称模型没有指定哪一侧朝上。':'当前帧是独立求解的高度镜像，二次背景为鞍形，不能称为同向背景候选的开口反向。';
    if(state.scenario==='attachment')return '改变附着，也改变了自由边与生长分区。请把它读作联合干预。';
    if(state.scenario==='repeat')return `当前 q=${fmt(state.g,2)}：seed7 为${background(a)}，seed43 为${background(b)}。两种种子不足以给出统计覆盖或稳定性证明。`;
    return '比较实际保存的局部附着薄片；背景指标和边缘残差分别描述不同部分。';
  }
  const ka=visibleMode(a),kb=visibleMode(b);
  if(ka===null||kb===null)return '低于可见阈值的波动不报褶数。看停机条件，再问有没有离开平面的降能方向。';
  if(ka!==kb)return `同 β = ${state.beta}，此刻外缘最显著的波动分别是 ${ka} 和 ${kb}（主模态 k）。差别来自实际求解，旋转不改变这个读数，混合波形不等于唯一褶数。`;
  return `两片此刻最显著的波动都是 ${ka}（主模态 k）；沿外缘比较相位与振幅，主模态相同不等于整个形状相同。`;
}
function drawStage(){
  if(!active()||!renderer||!['ring','edge','ear','attachment'].includes(state.view))return;
  renderer.clear();const c=$('surface'),phone=matchMedia('(max-width:600px)').matches,w=c.clientWidth,h=c.clientHeight;
  frames.forEach((f,i)=>renderer.draw(f,phone?{x:0,y:i*h/2+20,w,h:h/2-44}:{x:i*(w+24)/2,y:24,w:(w-24)/2,h:h-70},camera(),{input:state.input,growth:state.growth,boundary:state.boundary,point:selectedPoints[i]}));
  drawAttachment();
}
function initChartLayout(){
  const width=Math.max(57,$('rim-chart').clientWidth||1000);
  Object.assign(chartScale,{width,left:44,right:width-12,thetaMax:['ring','edge'].includes(target.view)?2*Math.PI:Math.PI});
  $('rim-chart').setAttribute('viewBox',`0 0 ${width} 170`);
  return chartScale;
}
function drawChart(){
  const kind=state.view,thetaMax=ringLike()?2*Math.PI:Math.PI;
  const max=Math.max(.25,...frames.filter(Boolean).flatMap(f=>f.rim.z.map(Math.abs))),bound=Math.ceil(max/.25)*.25;
  const {width,left,right}=initChartLayout();
  chartScale={min:-bound,max:bound,thetaMax,width,left,right};
  $('rim-chart').setAttribute('viewBox',`0 0 ${width} 170`);
  const x=t=>left+t/thetaMax*(right-left),y=z=>75-z/bound*58;
  let svg='';for(const z of [-bound,0,bound])svg+=`<path class="grid" d="M${left} ${y(z)}H${right}"/><text x="0" y="${y(z)+4}">${z>0?'+':''}${fmt(z,2)}</text>`;
  for(let j=0;j<=4;j++)svg+=`<text x="${x(thetaMax*j/4)}" y="160" text-anchor="${j===0?'start':j===4?'end':'middle'}">${Math.round(thetaMax*j/4*180/Math.PI)}°</text>`;
  svg+=`<text x="${left}" y="10">z / 初始横向半径</text><text x="${right}" y="10" text-anchor="end">A 琥珀　B 灰白</text>`;
  frames.forEach((f,i)=>{if(!f)return;const coords=Array.from(f.outer,(id,j)=>[x(f.materialAngles[id]),y(f.rim.z[j])]);if(ringLike())coords.push([x(thetaMax),y(f.rim.z[0])]);svg+=`<path class="line-${i?'b':'a'}" d="${coords.map((p,j)=>`${j?'L':'M'}${p.join(' ')}`).join(' ')}"/>`;});
  svg+='<g id="rim-cursor"></g>';$('rim-chart').innerHTML=svg;updatePoint();
}
function updatePoint(){
  const points=selectedPoints,p=points.find(Boolean);if(!p)return;
  const {max:bound,thetaMax,left,right}=chartScale,x=left+requestedAngle()/thetaMax*(right-left);
  $('rim-cursor').innerHTML=`<path class="cursor" d="M${x} 17V134"/>`+points.map((p,i)=>p?`<circle class="dot-${i?'b':'a'}" cx="${left+p.theta/thetaMax*(right-left)}" cy="${75-p.xyz[2]/bound*58}" r="4"/>`:'').join('');
  $('point-label').textContent=`请求 θ ${fmt(requestedAngle()*180/Math.PI,1)}°　`+points.map((p,i)=>p?`${i?'B':'A'} #${p.id} · θ ${fmt(p.theta*180/Math.PI,1)}° · z ${fmt(p.xyz[2],4)}`:'').join('　 /　');
}
function renderEvidence(){
  const articles=frames.map((f,i)=>{
    if(f?.kind==='edge')return edgeEvidence(f,i);
    if(f?.stabilityStage)return `<article><h4>${i?'B':'A'} · ${escape(f.id)}</h4><p>坐标来自 stability 的 surfaces.bin，显示误差 ≤5.89e−8；双精度权威为对应 NPZ 的 P_${f.stabilityStage}。下方局部证据逐项区分此坐标与源档案。<a href="../experiments/stability/data/v1/${f.stabilityID}.npz">双精度坐标与向量</a> · <a href="../experiments/stability/data/v1/${f.stabilityID}.json">完整诊断</a></p></article>`;
    if(!f)return `<article><h4>${i?'B':'A'} · 缺少实际帧</h4><p>此条件没有样本，不补齐、不插值、不借用其他载荷。</p></article>`;
    const ring=f.kind==='ring',c=f.config,o=f.status.ear_observation;
    const command=f.kind==='attachment'?attachmentCommand(f):ring?(f.run.group==='legacy'?`uv run --locked folds baseline --out outputs/legacy-new`:`uv run --locked python -m experiments.ring.study run --spec experiments/ring/sampling.json --only ${f.id} --out outputs/ring-new`):f.provenance?.source_case?`uv run --locked python -m experiments.ear.run --matrix ${f.provenance.source_matrix==='intervention-v1'?'intervention':'primary'} --resume-from experiments/ear/data/${f.provenance.source_matrix} --out outputs/ear-restart-new`:`uv run --locked python -m experiments.ear.run --matrix ${f.id.startsWith('intervention-v1')?'intervention':'primary'} --case ${f.id.split('/')[1]} --out outputs/ear-new`;
    let extra='';
    if(ring){extra=`<dt>外缘定义</dt><dd>材料角 θ，去均值 RMS=${fmt(f.status.rim_rms)}；可见阈值 .001。主谱峰功率占比 ${f.status.peak_power_fraction==null?'—':fmt(f.status.peak_power_fraction*100,2)+'%'}。低幅不报告 k。</dd><dt>数值引导</dt><dd>${f.run.group==='legacy'?'每加载步 σ=1e-4 高度噪声；原型宽松停机。':'当前载荷面内预检，最低负曲率簇的种子组合，降能回溯后松弛；没有目标波数或未来帧。'} ${c.mesh.n}×${c.mesh.m}，${escape(c.mesh.diagonal)} 对角线。</dd>`;
      if(state.scenario==='flat')extra+=`<dt>独立二阶诊断</dt><dd>${state.beta===.0008?'β=.0008,g=.06：平面最低高度曲率 −1.25678642e−4，完整能量中心差分 −1.25678591e−4。':state.beta===.0002?'β=.0002,g=.03：平面最低高度曲率 −4.10815812e−4，完整能量中心差分 −4.10815782e−4。':'此处不把小 RMS 当作二阶判据。'} 这些值来自注明载荷的面内分支，不是当前每个非平面帧的 Hessian。<a href="../docs/RESULTS.md">诊断说明</a> · <a href="../data/results/v1/diagnosis/beta-${state.beta===.00005?'5e-05':state.beta}/history.json">平面诊断原档案</a></dd>`;
    }else{
      extra=`<dt>指定输入与实际面积</dt><dd>w=${c.width}，附着半宽 a=${c.attachment}，${c.n}×${c.m}，${escape(c.diagonal)}；单次 iid 噪声 σ=${c.noise_sigma}，mirror=${c.mirror}。目标自然面积 ${fmt(f.status.target_area)}（比值 ${fmt(f.status.target_area_ratio,2)}）；实际面积 ${fmt(o.actual_area)}。</dd><dt>分开看背景与边缘</dt><dd>核心刚体对齐后的二次背景特征值 [${o.quadratic_eigenvalues.map(v=>fmt(v,5)).join(', ')}]；有符号背景位移 ${fmt(o.cup_depth)}，外弧残差 RMS ${fmt(o.rim_residual_rms)}。同号仅是候选描述，不等于自然木耳杯形或稳定性。</dd>`;
      if(f.kind==='attachment')extra+=`<dt>独立输入 F / G 与匹配扰动</dt><dd>固定整段 F=${2*c.attachment}，生长参考整段 G=${2*c.growth_attachment}。全部材料点 seed 场再按实际 fixed 清零；共同自由点逐点同扰动。G 的变化同时减少基部相对增长、补偿其余区域，未单独分离这两个作用。</dd>`;
      if(f.provenance?.source_case){const p=f.provenance,record=p.source_record||study[f.kind].get(`${p.source_matrix}/${p.source_case}`).frames[p.source_frame];extra+=`<dt>重启来源（没有再次加噪）</dt><dd>${escape(p.source_matrix)}/${escape(p.source_case)}${p.source_frame==null?'':`，源帧 ${p.source_frame}`}，源 q=${record.area_excess}，源力∞=${sci(record.solver.free_gradient_inf)}。重启从原失败坐标开始，清空 L-BFGS 历史，原失败保留。<a href="../experiments/${f.kind==='attachment'?'attachment':'ear'}/data/${escape(p.source_matrix)}/${escape(p.source_case)}/history.json">源记录</a><br>源 SHA256：<code>${escape(JSON.stringify(p.source_sha256))}</code></dd>`;}
    }
    return `<article><h4>${i?'B':'A'} · ${escape(f.id)} / 帧 ${f.fi}</h4><dl><dt>实际载荷与条件</dt><dd>${ring?'g':'q'}=${f.g}，β=${f.beta}，seed=${f.seed}。${f.valid?'通过当前一阶力与静态几何筛选':'未通过验收，仅作诊断'}。</dd><dt>求解器退出与独立力容差</dt><dd>SciPy success=${f.success}；force_converged=${f.force}；自由梯度∞=${sci(f.gradient)}，验收 ≤1e−7。<br>${escape(f.stop)}</dd><dt>能量</dt><dd>伸展 ${sci(f.energy[0])}；弯曲 ${sci(f.energy[1])}。不跨网格作物理能量排名。</dd><dt>几何、稳定性与接触</dt><dd>${escape(f.geometry)}：只覆盖当前静态零厚度表面。unknown 是未认证；${stabilityCase(study,f)?'此源帧有下方点名的局部二阶补充':'此帧非平面稳定性未评估'}，接触未建模。</dd>${extra}</dl><div class="source-links"><a href="${f.archive}history.json">完整记录 JSON</a><a href="${f.archive}history.npz" download>双精度 NPZ</a>${ring?`<a href="${f.archive}preflight.npz" ${f.run.group==='legacy'?'hidden':''}>预检谱 NPZ</a>`:`<a href="${f.archive}trajectory.json">浏览器全轨迹</a>`}</div><details><summary>完整输入与档案身份</summary><pre>${escape(JSON.stringify({config:c,archive_sha256:ring?f.run.archive_sha256:undefined,provenance:f.provenance,software:ring?undefined:f.trajectory.software},null,2))}</pre></details><p class="caption">单线程复算，输出新目录：</p><pre>OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 ${escape(command)}</pre></article>`;
  });
  const pair=study.ring?.index.comparisons.find(c=>c.a===frames[0]?.id&&c.b===frames[1]?.id);
  const comparison=pair?.frames.find(f=>Math.abs(f.g-state.g)<1e-10);
  let branch='';
  if(comparison){const c=comparison;branch=`<article class="pair-evidence"><h4>共同载荷下的外缘对照</h4><p>${c.relation==='different_visible_k'?'主模态不同':c.relation==='near_flat_involved'?'含低幅样本，不做相位或形状分类':c.relation==='same_k_similar_rim_up_to_symmetry'?'主峰相同，外缘在对称对齐后接近':'外缘形状比较'}。${c.normalized_shape_distance==null?'':`归一化形状距离 ${fmt(c.normalized_shape_distance)}；有量纲对齐 RMS 距离 ${fmt(c.aligned_rms_distance)}；B/A 振幅比 ${fmt(c.amplitude_ratio,4)}。`}对齐尝试材料角平移、材料角反射和高度反射，不拟合振幅；1024 角采样的相移分辨率有限。接近阈值 .1 是公开的描述约定，不是理论分支或整个三维等价证明。当前画面与高度图保持未对齐原坐标。</p><div class="source-links"><a href="../experiments/ring/data/v1/map.json">逐载荷比较原记录</a><a href="../experiments/ring/FORMAT.md">距离与相位定义</a></div></article>`;}
  // A side keeps its disclosure and archive links while the same sample advances.
  // A different sample or missing frame explicitly ends that evidence's lifetime.
  const keyed=articles.map((html,i)=>html.replace('<article>',`<article data-evidence-key="${i}:${escape(frames[i]?.kind+':'+frames[i]?.id)}">`));
  patchEvidence($('evidence-body'),branch+keyed.join(''));
}
function attachmentCommand(f){
  const p=f.provenance,dir=f.id.split('/')[0],matrix=dir.includes('diagonal')?'diagonal':dir.includes('control')?'controls':'primary';
  return p?.source_case?`uv run --locked python -m experiments.attachment.run --matrix ${matrix} --case ${p.source_case} --resume-from experiments/attachment/data/${p.source_matrix} --out outputs/attachment-restart-new`:`uv run --locked python -m experiments.attachment.run --matrix ${matrix} --case ${f.id.split('/')[1]} --out outputs/attachment-new`;
}
function attachmentFinding(){
  const current=ATTACHMENT_CASES.map(base=>getFrame(study,'attachment',attachmentID(study,base,state),state.g));
  if(state.g===0)return '当前 q=0：四格是初始平片校验，尚未施加增长，不能据此谈同向背景。';
  if(current.some(f=>!f||!f.valid))return `当前 q=${fmt(state.g,2)} 的四格包含失败或缺失，只保留现场，不能形成有效四格结论。切换“有效原帧 / 同载荷重启”可检查已归档的有界重启。`;
  if(state.diagonal==='backward'){
    const facts=`当前 backward、seed7、q=${fmt(state.g,2)}：${current.every(f=>background(f)==='鞍形')?'四格均为鞍形，同向背景候选在此连边下没有出现。':'四格背景请逐格读数。'}`;
    const matchedState={...state,diagonal:'alternating',control:'primary'};
    const matched=ATTACHMENT_CASES.map(base=>getFrame(study,'attachment',attachmentID(study,base,matchedState),state.g));
    if(matched.some(f=>!f||!f.valid))return facts+'同载荷、seed7、相同取数方式的 alternating 四格包含失败或缺失，不能形成完整连边对照。';
    const lost=ATTACHMENT_CASES.filter((base,i)=>matched[i].status.ear_observation.bowl_same_sign&&current[i].status.ear_observation.quadratic_eigenvalues[0]*current[i].status.ear_observation.quadratic_eigenvalues[1]<0);
    if(lost.length)return facts+`同载荷、seed7、相同取数方式下，${lost.join(' / ')} 从 alternating 的同向背景变为 backward 的鞍形；这些候选对连边敏感，不能据此归因实物木耳机制。`;
    return facts+(matched.every(f=>!f.status.ear_observation.bowl_same_sign)?'同载荷 alternating 也未出现同向背景候选；当前不能据此判断候选对连边敏感。':'同载荷有效对照中未发现同向背景转为鞍形；当前不作候选消失的结论。');
  }
  return `当前 alternating、q=${fmt(state.g,2)}：G=.5 两组为${background(current[0])} / ${background(current[2])}；G=1 两组为${background(current[1])} / ${background(current[3])}。${current[1].status.ear_observation.bowl_same_sign&&current[3].status.ear_observation.bowl_same_sign?'仅改变生长分区已出现同向背景候选；扩大固定范围不是此候选的必要条件。':'当前帧尚不能支持“改变 G 后出现同向背景候选”；可继续检查后续实际载荷。'}`;
}
function inputDiagram(f,i){
  // Input schedules exist independently of whether this load has a saved equilibrium.
  const id=ids()[i],t=f?.trajectory||study.attachment.get(id),li=t.config.area_excess.indexOf(state.g),lambda=t.face_lambda_schedule[li];
  const xy=id=>[160+t.X[id][0]*132,142-t.X[id][1]*132];
  const lines=(edges,cls)=>`<path class="${cls}" d="${edges.map(([a,b])=>`M${xy(a).join(' ')}L${xy(b).join(' ')}`).join(' ')}"/>`;
  return `<article data-input-id="${escape(id)}"><h4>${i?'B':'A'} · F=${2*t.config.attachment} / G=${2*t.config.growth_attachment}</h4><svg viewBox="0 0 320 160" role="img" aria-label="${i?'B':'A'}实际固定段与指定生长输入，q=${state.g}">${t.F.map((face,j)=>{const v=Math.max(0,Math.min(1,lambda[j]-1)),colour=[128+104*v,128+22*v,128-64*v].map(Math.round);return `<polygon data-face="${j}" data-lambda="${lambda[j]}" points="${face.map(id=>xy(id).join(',')).join(' ')}" fill="rgb(${colour.join(',')})"/>`;}).join('')}${lines(t.growth_reference_edges,'growth-reference')}${lines(t.fixed_edges,'fixed-segment')}${lines(t.growth_excluded_edges,'growth-excluded')}</svg><p class="caption">${t.fixed.length} 个固定点；指定目标面积 ${fmt(t.target_area_schedule[li])}。${f?'下方读数来自该载荷求解。':'此载荷无求解帧，输入仍可回读，不冒充结果。'}</p></article>`;
}
function renderAttachment(){
  if(state.view!=='attachment')return;
  attachmentFrames=ATTACHMENT_CASES.map(base=>getFrame(study,'attachment',attachmentID(study,base,state),state.g));
  $('attachment-inputs').innerHTML=frames.map(inputDiagram).join('');
  const t=study.attachment.get(ids()[0]),a0=t.face_area0.reduce((s,a)=>s+a,0),target=t.target_area_schedule[t.config.area_excess.indexOf(state.g)];
  $('attachment-area').textContent=`共同 β=.0002，w=.08；每步 Σ A₀ λ²=(1+q)A₀。当前 A₀=${fmt(a0,9)}，q=${fmt(state.g,2)}，总目标自然面积=${fmt(target,9)}（初始横向半径²）。实际三维面积另列于证据，不能用它代替输入目标。共同自由点的初始噪声逐点相同；改变 F 只清零新增固定点，不重新抽样。`;
  attachmentFrames.forEach((f,i)=>{
    $('attachment-cells').children[i].lastElementChild.textContent=!f?'缺少该载荷帧':`${background(f)} · ${f.provenance?.source_case?'重启':'原始'}${f.valid?'':' · 未通过验收'}`;
  });
  $('attachment-finding').textContent=attachmentFinding();drawAttachment();
}
// Selection is a control, so it follows target even while cell evidence is retained.
function syncAttachmentSelection(){
  if(!$('attachment-cells').children.length){
    for(const base of ATTACHMENT_CASES){
      const button=document.createElement('button');button.dataset.case=base;button.setAttribute('aria-label',`选择右侧 ${base}`);
      button.append(document.createElement('span'),document.createElement('span'));button.lastElementChild.textContent='正在读取目标帧';
      button.onclick=()=>requestChange({fixedRange:base.slice(1,3),growthRegion:base.slice(5,7)});
      $('attachment-cells').append(button);
    }
  }
  $('attachment-cells').querySelectorAll('button').forEach(b=>{
    const selected=b.dataset.case===`F${target.fixedRange}-G${target.growthRegion}`;
    b.setAttribute('aria-pressed',String(selected));b.firstElementChild.textContent=b.dataset.case.replace('-',' / ')+(selected?' · 右侧':'');
  });
}
function drawAttachment(){
  if(!active()||state?.view!=='attachment'||!attachmentRenderer)return;
  const c=$('attachment-canvas'),w=c.clientWidth,h=c.clientHeight;
  attachmentRenderer.clear();
  attachmentFrames.forEach((f,i)=>attachmentRenderer.draw(f,{x:i%2*w/2,y:Math.floor(i/2)*h/2+26,w:w/2,h:h/2-58},camera(),{boundary:true,point:f?pointAt(f,requestedAngle()):null}));
}

function buildMap(){
  if(mapFrames.length){drawMap();return;}
  $('map-head').innerHTML=GROWTH.map(g=>`<span>g ${fmt(g,2)}</span>`).join('');
  $('map-side').innerHTML=BETAS.map(b=>`<span>β ${b}</span>`).join('');
  $('map-cells').innerHTML=BETAS.flatMap(beta=>GROWTH.map(g=>{
    const f=getFrame(study,'ring',ringID(beta),g);mapFrames.push(f);
    const k=visibleMode(f);return `<button data-beta="${beta}" data-g="${g}" aria-label="β ${beta}，g ${g}，${k==null?'近乎平坦':`主模态 ${k}`}，打开加载历程">${k==null?'近乎平坦':`k ${k}`}</button>`;
  })).join('');
  $('map-cells').querySelectorAll('button').forEach(b=>b.onclick=()=>{
    if(mapDragged)return;navigate({...target,view:'ring',scenario:'seeds',beta:Number(b.dataset.beta),seed:availableSeeds(study,Number(b.dataset.beta)).find(s=>s!==7)??19,g:Number(b.dataset.g)});
  });drawMap();
}
function mapOverflows(){const el=document.querySelector('.map-scroll');return el.scrollWidth>el.clientWidth;}
function drawMap(){if(!active()||state.view!=='map')return;document.querySelector('.map-scroll').classList.toggle('overflowing',mapOverflows());if(!mapRenderer)return;mapRenderer.clear();const w=$('map-canvas').clientWidth;mapFrames.forEach((f,i)=>mapRenderer.draw(f,{x:i%9*w/9,y:Math.floor(i/9)*102,w:w/9,h:88},camera()));}
function setPoint(theta){editPresentation({point:theta/(['ring','edge'].includes(target.view)?2*Math.PI:Math.PI)});}
let mapDragged=false;
function bindCamera(element,map=false){let start=null;
  element.addEventListener('pointerdown',e=>{if(e.pointerType==='mouse'&&e.button!==0)return;if(map&&e.pointerType==='touch'&&mapOverflows())return;start={x:e.clientX,y:e.clientY};if(map)mapDragged=false;if(!map)element.setPointerCapture(e.pointerId);});
  element.addEventListener('pointermove',e=>{if(!start)return;const dx=e.clientX-start.x,dy=e.clientY-start.y;if(map&&Math.hypot(dx,dy)>4)mapDragged=true;if(map&&!mapDragged)return;editPresentation({az:target.az+dx*.009,el:target.el+dy*.009});start.x=e.clientX;start.y=e.clientY;});
  const end=()=>{if(start){start=null;writeHash();if(map)setTimeout(()=>{mapDragged=false;},0);}};element.addEventListener('pointerup',end);element.addEventListener('pointercancel',end);element.addEventListener('pointerleave',()=>{if(map)end();});
  if(!map)element.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','+','=','-'].includes(e.key))return;e.preventDefault();if(e.key==='Home')editPresentation(DEFAULT_CAMERA);else if(['+','=','-'].includes(e.key))editPresentation({zoom:target.zoom+(e.key==='-'?-.1:.1)});else editPresentation({az:target.az+(e.key==='ArrowRight'?.12:e.key==='ArrowLeft'?-.12:0),el:target.el+(e.key==='ArrowUp'?.12:e.key==='ArrowDown'?-.12:0)});});
}
// Playback advances intent on its own clock. No resource callback schedules input.
function tick(){
  if(!playing)return;
  if(target.g===loads.at(-1)){stop();return;}
  requestChange({g:moveTarget(study,target,1).g},{playback:true});
  timer=setTimeout(tick,850);
}
function viewportAnchor(){
  const candidates=[...Array.from(pressedControls.values()).reverse(),document.activeElement,lastControl];
  for(const element of candidates){if(!element||!$('experiment').contains(element)||!element.matches(controlSelector))continue;const r=element.getBoundingClientRect();if(r.height&&r.bottom>0&&r.top<innerHeight){
    if(pressedControls.size){
      // Retain the scroll range BEFORE content below the touch can shrink. At
      // the bottom, scroll clamping would otherwise move even unchanged nodes.
      gestureSpace??={padding:$('experiment').style.paddingTop,minHeight:document.body.style.minHeight,top:parseFloat(getComputedStyle($('experiment')).paddingTop)||0};
      document.body.style.minHeight=Math.max(document.documentElement.scrollHeight,document.body.getBoundingClientRect().height)+'px';
    }
    return{element,top:r.top,pointerEpoch};
  }}
  return null;
}
function restoreViewportAnchor(anchor){
  if(!anchor?.element.isConnected||anchor.pointerEpoch!==pointerEpoch)return;
  const delta=()=>anchor.element.getBoundingClientRect().top-anchor.top;
  window.scrollBy(0,delta());
  if(!gestureSpace||!pressedControls.size)return;
  const remainder=delta();
  // scrollBy is bounded at BOTH ends. Supply only its missing range, without
  // delaying the data commit or changing native input/activation semantics.
  if(remainder<-.5){gestureSpace.top-=remainder;$('experiment').style.paddingTop=gestureSpace.top+'px';}
  else if(remainder>.5)document.body.style.minHeight=(document.documentElement.scrollHeight+remainder)+'px';
  window.scrollBy(0,delta());
}
function releaseGestureSpace(){
  if(!gestureSpace)return;
  $('experiment').style.paddingTop=gestureSpace.padding;document.body.style.minHeight=gestureSpace.minHeight;gestureSpace=null;
}
function afterPointerActivation(){
  const space=gestureSpace,epoch=pointerEpoch;
  const release=()=>{if(!pressedControls.size&&epoch===pointerEpoch&&space===gestureSpace)releaseGestureSpace();};
  // Observe the native click through its default action. The two-frame fallback
  // also releases a mouseup that does not click (e.g. release outside a button).
  requestAnimationFrame(()=>requestAnimationFrame(release));
}
function bind(){
  // Touch need not focus the pressed element. Its live gesture owns the anchor
  // until up/cancel; after that, native keyboard focus takes precedence again.
  window.addEventListener('pointerdown',e=>{
    const element=e.target.closest?.(controlSelector);
    if(!element||!$('experiment').contains(element))return;
    pressedControls.delete(e.pointerId);pressedControls.set(e.pointerId,element);
    lastControl=element;pointerEpoch++;
  },true);
  const endPointer=e=>{if(pressedControls.delete(e.pointerId)){pointerEpoch++;afterPointerActivation();}};
  window.addEventListener('pointerup',endPointer,true);
  window.addEventListener('pointercancel',endPointer,true);
  window.addEventListener('click',()=>{if(!pressedControls.size){const epoch=pointerEpoch;setTimeout(()=>{if(epoch===pointerEpoch&&!pressedControls.size)releaseGestureSpace();},0);}},true);
  window.addEventListener('hashchange',()=>navigate(readState()));
  $('stability-id').onchange=()=>requestChange({stabilityID:$('stability-id').value});
  $('scenario').onchange=()=>{const scenario=$('scenario').value,patch={scenario};if(target.view==='edge')patch.g=scenario==='fixedg'?.24:.06;if(target.view==='ring'&&scenario==='flat'){patch.beta=.0008;patch.g=.06;}if(target.view==='ear'&&scenario==='custom')[patch.earA,patch.earB]=ids(target);requestChange(patch);};
  $('beta').onchange=()=>requestChange({beta:Number($('beta').value)});
  $('seed').onchange=()=>requestChange({seed:Number($('seed').value)});
  $('again').onclick=()=>requestChange({seed:nextSeed(study,target.beta,target.seed)});
  for(const [id,key]of [['fixed-range','fixedRange'],['growth-region','growthRegion'],['diagonal','diagonal'],['control','control'],['source','source']])$(id).onchange=()=>requestChange({[key]:$(id).value});
  $('load').oninput=()=>requestChange({g:loads[Number($('load').value)]});
  for(const [id,step]of [['prev',-1],['next',1]])$(id).onclick=()=>requestChange({g:moveTarget(study,target,step).g});
  $('play').onclick=()=>{if(playing){stop('paused');return;}const resume=playbackMode==='paused';setPlayback('playing');requestChange({g:!resume||target.g===loads.at(-1)?loads[0]:target.g},{playback:true});timer=setTimeout(tick,850);};
  $('reset').onclick=$('map-reset').onclick=()=>editPresentation(DEFAULT_CAMERA);
  for(const [id,delta]of [['zoom-in',.1],['zoom-out',-.1]])$(id).onclick=()=>editPresentation({zoom:target.zoom+delta});
  for(const k of ['input','growth','boundary'])$(k).onchange=()=>editPresentation({[k]:$(k).checked});
  $('point').oninput=()=>setPoint(pointAngles[Number($('point').value)]);
  $('retry').onclick=()=>navigate(target,{retry:true});
  const trace=e=>{
    lastControl=$('rim-chart');initChartLayout();
    const ctm=$('rim-chart').getScreenCTM();if(!ctm)return;
    const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(ctm.inverse());
    const fraction=Math.max(0,Math.min(1,(p.x-chartScale.left)/(chartScale.right-chartScale.left)));
    setPoint(fraction*(['ring','edge'].includes(target.view)?2*Math.PI:Math.PI));
  };
  $('rim-chart').onpointermove=trace;$('rim-chart').onpointerdown=trace;
  bindCamera($('surface'));bindCamera($('map-cells'),true);
  new ResizeObserver(()=>{if(metadataReady&&isExperiment(target))initChartLayout();if(active()&&isExperiment(state)&&frames.length)drawChart();drawStage();drawMap();}).observe(document.querySelector('main'));
  document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();});
}
function present(){
  if(!active())return;
  state=Object.freeze({...state,...Object.fromEntries(PRESENTATION.map(k=>[k,target[k]]))});
  selectPoints();if(isExperiment(state)){updatePoint();drawStage();}drawMap();drawAttachment();
  $('growth-key').hidden=!target.growth;$('input-note').hidden=!target.input;
}
function editPresentation(patch){
  // Only the fields changed by this event enter the target. Error/retry keeps it too.
  target=normalizeTarget(study,{...target,...patch});writeHash();syncControls();present();
}
const requestChange=(patch,options)=>navigate({...target,...patch},options);
function pendingUI(){
  const retained=active()&&isExperiment(state)&&!$('experiment').hidden;
  navigation.retained=retained;
  $('loading').hidden=false;$('loading').classList.toggle('scene-pending',isExperiment(target));
  $('loading').textContent=retained?'正在读取目标帧；曲面与证据仍为上次已显示帧…':'正在读取本地真实样本…';
  $('error').hidden=true;$('experiment').setAttribute('aria-busy','true');
}
async function navigate(value,{playback=false,retry=false}={}){
  const ticket=++revision,pageChanged=pageView!==value.view;
  pageView=value.view;
  if(!playback&&!retry)stop();
  target=Object.freeze({...value});metadataReady=hasMetadata(target);
  if(metadataReady)target=normalizeTarget(study,target);
  navigation={status:'loading',revision:ticket,view:target.view};
  writeHash();
  if(pageChanged){
    releaseGestureSpace();
    pressedControls.clear();pointerEpoch++;lastControl=null;state=null;frames=[];attachmentFrames=[];selectedPoints=[];
    for(const id of ['experiment','map-view','about-view','nature-view'])$(id).hidden=true;
    renderer?.clear();attachmentRenderer?.clear();$('growth-key').hidden=true;$('input-note').hidden=true;
    for(const selector of ['#finding','#rim-chart','#point-label','#evidence-body','#local-evidence','#attachment-cells','#attachment-inputs','#attachment-finding','#attachment-area','#load-caption','#rim-title','#rim-help','#edge-detail', '.sample-name','.metrics'])document.querySelectorAll(selector).forEach(el=>el.replaceChildren());
    window.scrollTo(0,0);
  }
  pendingUI();if(metadataReady)syncControls();
  try{
    await loadMetadata(study,target);if(ticket!==revision)return;
    target=normalizeTarget(study,target);metadataReady=true;writeHash();syncControls();present();
    const selection=target;
    await loadScene(study,selection);if(ticket!==revision)return;
    const anchor=viewportAnchor();
    state=Object.freeze({...target});update();restoreViewportAnchor(anchor);
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    if(ticket!==revision)return;
    if(isExperiment(state))drawChart();drawStage();drawMap();
    restoreViewportAnchor(anchor);
    $('loading').hidden=true;$('error').hidden=true;$('experiment').setAttribute('aria-busy','false');
    navigation={status:'ready',revision:ticket,view:target.view,hash:location.hash};
  }catch(error){
    if(ticket!==revision)return;
    // Failure describes availability, never rolls back target or playback input.
    navigation={status:'error',revision:ticket,view:target.view,retained:active(),error:error.message};
    $('loading').hidden=true;$('error').hidden=false;$('error').classList.toggle('scene-pending',isExperiment(target));$('experiment').setAttribute('aria-busy','false');
    $('error-message').textContent=error.message+'。可在页尾重新读取当前目标，或从顶部切换。';
  }
}
target=Object.freeze(readState());
try{renderer=new SurfaceRenderer($('surface'));}catch(error){$('canvas-fallback').hidden=false;console.warn('三维显示不可用',error);}
try{mapRenderer=new SurfaceRenderer($('map-canvas'));}catch(error){$('map-fallback').hidden=false;console.warn('三维地图不可用',error);}
try{attachmentRenderer=new SurfaceRenderer($('attachment-canvas'));}catch(error){console.warn('附着四格三维不可用',error);}
bind();
// Read-only verification: target and committed display are intentionally distinct.
Object.defineProperty(window,'folds',{value:Object.freeze({snapshot:()=>({target:{...target},display:active()?{...state}:null,navigation:{...navigation,requested:navigation.status==='ready'?undefined:{...target}},state:{...(active()?state:target)},loads:[...loads],playing,playbackMode,
    pointAngles:[...pointAngles],requestedAngle:state?requestedAngle():0,frames:frames.map((f,i)=>f?{kind:f.kind,id:f.id,fi:f.fi,g:f.g,valid:f.valid,stabilityStage:f.stabilityStage,stabilityID:f.stabilityID,provenance:f.provenance,targetArea:f.status.target_area,point:selectedPoints[i],rimRms:f.rim.rms,visibleK:visibleMode(f),gradient:f.gradient,geometry:f.geometry,positions:Array.from(f.positions),faces:Array.from(f.faces),X:Array.from(f.X),lambda:Array.from(f.lambda),archive:f.archive}:null),
    attachmentFrames:attachmentFrames.map(f=>f?{id:f.id,fi:f.fi,g:f.g,valid:f.valid,shape:background(f),archive:f.archive}:null),attachmentUploads:attachmentRenderer?.uploads,uploads:renderer?.uploads,mapUploads:mapRenderer?.uploads,camera:active()?{...camera()}:null,chart:{...chartScale},webglError:renderer?.gl.getError()})})});
await navigate(target);
