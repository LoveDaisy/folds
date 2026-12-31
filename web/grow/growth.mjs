// Copy and evidence for the two new histories. Rendering always consumes Library frames.
const $=id=>document.getElementById(id),pct=v=>Math.round(v*100)+'%',num=v=>Number(v).toExponential(5);
export const loads={overfold:[0,.04,.06,.09,.12,.16,.20,.24],fork:[0,.04,.06,.08,.10,.12],frond:[0,.04,.06,.09]};
export const modern=scene=>scene==='overfold'||scene==='fork';
export const names={narrow:'集中到窄边',spread:'继续给宽带',refined:'窄边 · 144×42',relinked:'窄边 · 换连边',edge:'集中到窄边',broad:'继续给宽带'};
const conditionName=(state,rec)=>state.scene==='overfold'&&state.pair==='resolution'&&rec.case==='narrow'?'窄边 · 96×28':state.pair==='mesh'&&rec.case==='narrow'?'窄边 · 原连边':names[rec.case];
// Frames are already checked against requested slots. Keep every reading attached to that slot.
const readings=(state,frames,describe)=>frames.map((f,i)=>f.missing?null:`${state.compare?`第${i+1}片（${conditionName(state,f.rec)}）`:conditionName(state,f.rec)}：${describe(f.rec)}`).filter(Boolean).join('；')+'。';
export function controls(state,cases){
  const deep=state.scene==='overfold',resolution=deep&&state.pair==='resolution';
  $('question').textContent=resolution?'同一处，加密后还会急折吗？':deep?'长在窄边，薄片会折回去吗？':'同一段边，怎样长出细褶？';
  $('premise').textContent=resolution?'认住旧网格最急折的那块材料，看它在两张网格上怎样折回。':deep?'先长出大起伏，再把生长给窄边。转一转，看它如何折回。':'同一圈四个宽波。再长一点，窄边和宽带会怎样不同？';
  $('pair-label').hidden=!deep;$('pair').options[0].textContent='改变生长位置';$('pair').options[1].textContent='换连边挑战';
  $('condition-label').textContent=resolution?'网格':deep&&state.pair==='mesh'?'三角连边':'后段长在';
  $('condition').options[0].textContent=resolution?'窄边 · 96×28':deep&&state.pair==='mesh'?'窄边 · 原连边':names[cases[0]];
  $('condition').options[1].textContent=names[cases[1]];
  $('input').options[1].textContent='叠看生长场';$('input').options[2].textContent='平片上的生长场';
  $('contact-label').hidden=true;$('contact').disabled=true;
  $('detail-view').hidden=false;$('detail-view').textContent=resolution?'看同一处':deep?'近看急折':'近看这段边';
  $('trace-label').hidden=deep;$('trace').checked=state.trace;
}
export function narrative(state,frames,scale){
  const deep=state.scene==='overfold',v=loads[state.scene][state.step];
  let text;
  if(deep){
    text=v===0?'平片只固定短基部的位置。三维轮廓与褶数都没有预先画好。':v<=.06?(state.pair==='mesh'?'同样先给宽带生长。换连边也改变扰动支路，前史不逐点相同。':'先在宽带上生长，形成整体大起伏。到 +6% 为止，生长对照共享同一条路径。'):state.pair==='mesh'?'同样给窄边生长，只改三角连边。急折仍出现，但细节与扰动支路都变了，不能称为收敛。':state.compare?'同样的目标面积：宽带长出大起伏，窄边把起伏收成急折。':state.variant==='a'?'生长集中到窄边，整体起伏上叠出更细、更急的折。':'同量继续给宽带，主要加深整体起伏。';
    if(v>=.12)text+=' '+readings(state,frames,r=>`这帧有 ${r.geometry.down_faces} 个朝下的三角面`);
  }else{
    text=v===0?'同一张平环，内圈只固定位置。先转一转，再从平片重放。':v<.06?'宽带生长让整圈出现大起伏。微扰选择实际支路，没有规定四个波。':v===.06?'到 +6%，两条路径完全相同：整圈四个宽波，正面这段边只有一个峰。':state.compare?'等量再长，比较生长位置如何改变正面同一段边。':state.variant==='a'?'生长集中到窄边，正面同一段边叠出更细的起伏。':'同量继续给宽带，正面这段边仍是宽波。';
    if(state.trace)text+=' 金色短弧追踪原顶点；'+readings(state,frames,r=>`这段有 ${r.trace.indices.length} 个局部峰（突出度 ≥ .005）`);
  }
  if(deep&&state.pair==='resolution'){
    text=v===.24?'旧位置在细网格上变圆，别处仍有急折。':'同一相对目标面积，观察'+(state.input==='shape'?'金色':'青蓝疏纹标出的')+'同一块材料。';
    text+=' '+readings(state,frames,r=>`同一处最大角 ${r.localMax.toFixed(2)}°，全片 ${r.geometry.adjacent_angle_deg[2].toFixed(2)}°`);
  }
  $('finding').textContent=text;
  const field=state.input!=='shape';$('legend').classList.toggle('field',field);
  $('legend').textContent=field?`金色 = 累积自然长度 λ，1—${scale.toFixed(3)}；同一场景共用色标。`:(deep?'指定生长位置；起伏与朝下的面由求解形成。正反面以明暗区分。':(state.trace?'金色短弧 = 同一材料段；圆点 = 本帧高度峰对应的原顶点。':'开启「追踪这段边」，看同一材料段从 1 峰到 4 峰。'));
  if(deep&&state.pair==='resolution'){$('legend').classList.add('field');$('legend').textContent=(field?`青蓝疏纹 = 固定材料小区；灰→暖金（含纹间底色）= 累积自然长度 λ，1—${scale.toFixed(3)}。`:'金色 = 旧网格末帧最急折处的固定材料小区。')+' 点「看同一处」放大，复位回全片。';}
  if(field&&state.trace&&!deep)$('legend').textContent+=' 短弧与圆点另外标出追踪段和本帧高度峰位置。';
  $('where').hidden=!field||deep&&state.pair==='resolution';
  $('where-title').textContent='给定：哪里多长？（区域示意）';
  $('where-copy').textContent=deep&&state.pair==='resolution'?'两网格按同一连续规则重新取样，指定相同的相对目标面积。':deep?'前 +6% 给宽带，后段给自由边附近的窄带；对照把同量继续给宽带。金色画的是给定的自然长度，不是实际厚度。':'前 +6% 给宽带，后段等量分到窄边或宽带。按材料面质心 r ≥ .94 统计，后段新增目标面积约 97.66% / 40.04% 落在最外圈。';
  $('where').classList.toggle('ring',!deep);
  $('where').dataset.scene=state.scene;
}
export function evidence(state,frames){
  const deep=state.scene==='overfold',box=$('frame-evidence');box.replaceChildren();
  for(const f of frames){
    const r=f.rec,a=document.createElement('article'),h=document.createElement('h2');h.textContent=names[r.case];a.append(h);
    const rows=[['原始身份',`${r.scene}/${r.case} · frame ${r.frame} · state ${r.state}`],['实际加载',`目标面积 +${pct(r.value)}；${r.target_area.toPrecision(12)} / ${r.reference_area.toPrecision(12)}`],['力与退出',`${num(r.force)}；${r.exit}`],['求解成功标志',deep?'自定义求解器，未定义 SciPy success':`success = ${r.success}（与力、稳定性分列）`],['总能量',num(r.energy)],['稳定性','一阶力通过；非平面 Hessian 未计算，not_assessed'],['网格',`${f.positions.length/3} 原顶点 / ${f.faces.length/3} 原三角面`],['指定输入',`gb = ${num(r.g_broad)}，ge = ${num(r.g_edge)}；固定 ${f.fixed.length} 个材料点的位置`]];
    if(deep){const g=r.geometry;rows.push(['朝下的面',`${g.down_faces} 面；参考面积占比 ${(g.down_reference_fraction*100).toFixed(4)}%（原始法向 nz < 0）`],['最急相邻面',`${g.adjacent_angle_deg[2].toFixed(2)}°；面 ${g.max_angle_pair.join(' / ')}`],['最近间隙',`${g.gaps.minimum.lower.toPrecision(10)}—${g.gaps.minimum.upper.toPrecision(10)}；材料距离 ${g.gaps.minimum.material_vertex_distance.toPrecision(8)}，${g.gaps.minimum.remote?'远处':'材料局部'}`],['防穿透凭据',`每次求解试探/接受路径由平片回放核验；${r.certificate.events} 个事件；排斥激活 ${r.certificate.active}`],['数值距离','硬保护 .00002；路径证明 .00004；激活 .00003；物理厚度未定义']);
    }else{rows.push(['材料追踪',`外圈原序号 [109,157)，材料角 ${(109*360/192).toFixed(3)}°—${(157*360/192).toFixed(3)}°，半开区间`],['这段的局部峰',`${r.trace.indices.join(', ')||'无'}；突出度 ${r.trace.prominences.map(num).join(', ')||'无'}；阈值 .005`],['主谱',`${r.spectrum.visible_k===null?'全外圈无可辨主峰':`全外圈 k = ${r.spectrum.visible_k}`}；高度 RMS = ${num(r.spectrum.rim_rms)}，可辨阈值 ${num(r.spectrum.visibility_threshold)}；局部峰不是独立模态`],['静态资格',`${r.geometry.status}；面倾角 ${r.shallow.tilt.toFixed(2)}° ≤85°，相邻面角 ${r.shallow.adjacent.toFixed(2)}° ≤45°`]);if(r.extraOuterShare!==null)rows.push(['后段面积在哪',`材料面质心 r ≥ .94：${(r.extraOuterShare*100).toFixed(4)}%`]);}
    if(state.scene==='overfold'&&state.pair==='resolution'){const d=f.mesh.materialDetail;rows.push(['固定材料区域',`中心 (${d.anchor.map(x=>x.toFixed(9)).join(', ')})，半径 ${d.radius}；旧网格 +24% 面4798/4799两面材料质心的平均位置，非共边中点`],['同一处夹角',`${r.localMax.toFixed(5)}°；按两相邻面材料质心的平均位置距中心 < .06 筛选；本帧原始法向`],['材料标记',`${d.faces.length} 面，按材料面质心距中心 < .06；形态用金色面，场视图用青蓝疏纹，纹间保留 λ 底色；边缘随三角面离散`]);}
    if(r.planarMinimum!==null)rows.push(['首次非零平面诊断',`q=.04，最低高度曲率 ${num(r.planarMinimum)}；不是临界点或非平面稳定性`]);
    const dl=document.createElement('dl');for(const [k,v]of rows){const dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=k;dd.textContent=v;dl.append(dt,dd);}a.append(dl);
    const links=document.createElement('div');links.className='links';for(const path of Object.keys(f.sources)){const el=document.createElement('a');el.href='../../'+path;el.textContent=path.split('/').at(-1);links.append(el);}a.append(links);box.append(a);
  }
}
export function sceneEvidence(state){
  const deep=state.scene==='overfold';
  $('assumptions').innerHTML=deep?`<h2>两种「折」要分开看</h2><p>平面失稳问的是平面平衡附近能否沿高度方向降能。首次非零保存载荷 +4% 的平面最低曲率为负。朝下的面问的是原始三角面法向是否 nz &lt; 0；主窄边路径在 +12% 保存帧还没有，+16% 首次有，故首次出现仅能定位在这两个保存帧之间。二者不是同一个阈值。</p><p>共同到 +6%，之后窄边和宽带具有相同目标面积；换连边挑战另有变化的扰动支路，不是网格收敛证明。短基部只固定位置，不夹持法向。没有指定褶数、三维轮廓或反折位置。</p><p>这套深折档案从实际平片逐次回放全部求解试探和接受路径，验证数值防穿透，所有试探排斥零激活。页面只重放加载保存帧；防穿透不是物理动力学。最小间隙发生在材料局部，正间隙不代表厚度，也不代表远处材料接触。非平面稳定性未评估，急折细节没有网格无关证明。</p><p>浅扇叶是另一套独立历史，只有到 +9% 的合格展示帧；其旧链接保留，不能与这里拼接成连续轨迹。</p>`:`<h2>同一段材料，比屏幕上的峰更可靠</h2><p>两条路径共享平片到 +6% 的全部顶点、实际扰动与初始支路。后段等目标面积到 +12%，分别给窄边或宽带。材料段由 +6% 的 r≈.803577305 材料圈低谷划分，取原角序 [109,157) 的外圈，随材料一起旋转。只在整圈周期高度上以突出度 ≥.005 找峰，再数落入段内的峰，不把单个峰认作分裂谱系。</p><p>主路径末帧外缘共16个局部峰，主谱仍是4；16峰不是16个独立模态。另一条较密加载历史可见12峰，初始扰动和步长也变化，不能称为收敛。<a href="../../experiments/fork/COUNTEREXAMPLE.md">反例和来源</a> · <a href="../../experiments/fork/data/dense-step/runs/edge/history.npz">较密路径原档案</a>。</p><p>平面诊断在正负两端分别建立高度曲率证据，见 <a href="../../experiments/fork/data/planar-v1/diagnosis.json">独立平面诊断</a>：正端 q=.0009765625，负端 q=.001015625。它们是另算的探针，不插入这里的轨迹；这里首次非零保存帧为 +4%，已非平面。</p><p>圆环只通过各保存帧的静态零厚度展示筛选，未证明帧间路径防穿透，没有接触响应。内圈只固定位置，未夹持法向。非平面稳定性未评估；SciPy success、力容差、平面曲率和可见起伏分别报告。</p>`;
  if(deep&&state.pair==='resolution')$('assumptions').innerHTML=`<h2>固定材料位置，分别看局部和全片</h2><p>标记（形态为金色，场视图为青蓝疏纹）固定在旧96×28网格 +24% 最急面对4798/4799的两面材料质心平均位置 (−.567672854, .911723306)，半径 .06。夹角以两相邻面材料质心平均位置筛选，不是共边中点；整面标色则按各面材料质心筛选。标记沿用曲面的光照与深度遮挡，不会透过前面的面；疏纹只作屏幕可辨识标记，不表示材料方向。</p><p>+24% 同一处最大角为135.66° / 49.25°，全片为135.66° / 135.74°；两片末帧全局极值的材料距离 .19015。其他帧读数逐帧回读。看同一处用两网格八帧共同固定范围，包含平片、标记区域及两末帧极值；播放不会跟随新极值或改变中心比例。用户可继续旋转缩放，复位回全片。</p><p>96×28与144×42同 q、同连续生长规则、同窄带、κ、保护和名义随机种子。参考面积2.128643574 / 2.129041570略异，同 q 是同相对目标面积。场重新取样，实际扰动RMS为7.8125e-5 / 3.90625e-5，选路也有别，不能把差异全部归因于离散误差。面数不能当褶数；这是有限网格挑战，不证明唯一性、网格收敛或追踪到同一条褶移动。</p><p>两条全路径受数值防穿透保护，排斥零激活，区别于卷带实际排斥。证书覆盖求解试探路径，非物理动力学；非平面稳定性未评估，厚度与真实接触未解决。</p><p><a href="../../experiments/refinement/RESULTS.md">有限网格挑战与原读数</a> · <a href="../../experiments/refinement/data/v1/comparison/readings.json">研究读数档案</a> · <a href="../../experiments/fork/COUNTEREXAMPLE.md">保留的圆环反例</a></p>`;
  const deepCases=state.compare?(state.pair==='mesh'?['narrow','relinked']:['narrow','spread']):[state.pair==='mesh'?(state.variant==='b'?'relinked':'narrow'):state.variant==='b'?'spread':'narrow'];
  $('recompute').textContent=deep&&state.pair==='resolution'?'见 experiments/refinement/README.md；只读核验：\nOPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.overfold.audit experiments/refinement/data/v1/narrow\n新求解（不覆盖档案）：\nOPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked --extra plot python -m experiments.refinement.study --out /tmp/grow-refinement-new --work /tmp/grow-refinement-work':deep?deepCases.map(name=>`OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.overfold.study --case ${name} --out /tmp/grow-${name} --native-dir /tmp/grow-native\nOPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.overfold.audit /tmp/grow-${name} --replay-dir /tmp/grow-${name}-replay --independent`).join('\n'):`OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.fork.replay --spec experiments/fork/data/v1/spec.json --out /tmp/fork-grow-new --native-dir /tmp/fork-grow-native\nuv run --locked python -m experiments.fork.report /tmp/fork-grow-new\nOPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.fork.audit /tmp/fork-grow-new --out /tmp/fork-grow-new/verification.json\nuv run --locked python -m experiments.fork.inspect experiments/fork/data/v1 --arm ${state.variant==='b'?'broad':'edge'} --frame ${state.step} --point 7813`;
}
