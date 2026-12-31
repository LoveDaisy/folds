import {formatNumber as fmt,STABILITY_BASE,stabilityCase} from './model.mjs';
const sci=n=>Number(n).toExponential(3);
// Patch display readouts in place. Unchanged archive links and disclosures remain
// native nodes, including focus and details.open. Keys end a node's lifetime when
// its evidence identity changes; this never retargets an already pressed link.
export function patchEvidence(element,html){
  const template=document.createElement('template');template.innerHTML=html;
  const key=n=>n.nodeType===1?(n.getAttribute('data-evidence-key')||(n.hasAttribute('data-stability-id')?'stability:'+n.getAttribute('data-stability-id'):n.matches('a')?'a:'+n.getAttribute('href'):null)):null;
  const compatible=(a,b)=>a.nodeType===b.nodeType&&a.nodeName===b.nodeName&&key(a)===key(b);
  function patch(parent,source){
    const unused=Array.from(parent.childNodes);
    const matches=Array.from(source.childNodes,next=>{
      const at=unused.findIndex(old=>compatible(old,next));
      return {next,old:at<0?null:unused.splice(at,1)[0]};
    });
    // Remove obsolete siblings first: inserting their replacements must never
    // detach an unchanged sibling just to move it past a soon-to-be-removed node.
    unused.forEach(n=>n.remove());
    matches.forEach(({next,old},i)=>{
      if(!old){parent.insertBefore(next.cloneNode(true),parent.childNodes[i]||null);return;}
      if(parent.childNodes[i]!==old)parent.insertBefore(old,parent.childNodes[i]||null);
      if(old.nodeType===3){if(old.data!==next.data)old.data=next.data;return;}
      if(old.nodeType!==1)return;
      for(const {name}of Array.from(old.attributes))if(!next.hasAttribute(name)&&!(old.matches('details')&&name==='open'))old.removeAttribute(name);
      for(const {name,value}of next.attributes)if(old.getAttribute(name)!==value)old.setAttribute(name,value);
      patch(old,next);
    });
  }
  patch(element,template.content);
}
export const EDGE_SCENARIOS={concentration:'等面积：p=3 / 16',moderate:'等面积：p=3 / 8',bending:'同 p=3：降低 β',mixed:'低 β：近纯五波 / 混合外缘',seed:'混合路径：换 seed19',amplitude:'混合路径：实际扰动减半',mesh:'匹配实际扰动：基础 / 加密网格',step:'混合路径：改细加载步长',unknown:'证书边界：原路径 / 细步',nominal:'阴性对照：名义减半、实际相同',fixedg:'固定 g：总目标面积并不相同'};
export function edgeFinding(frames,state){
  if(frames.some(f=>!f))return '两条路径只在实际保存的共同载荷比较；缺帧留白，不插值。';
  if(frames.some(f=>!f.valid))return '当前有几何 unknown 帧：未获得静态零厚度无交证书，不能作为可用形态。unknown 不等于已证实自交；未建模接触。';
  if(state.g===0)return '尚未生长：两张原始平片。后续结论只在对应实际载荷成立。';
  const [a,b]=frames;
  const lead=state.scenario==='nominal'?'名义扰动虽减半，回溯后实际都接受 .0025；坐标相同，不能证明幅度不敏感。':state.scenario==='mesh'?'这组实际接受扰动同为 .00125；换网格仍改变离散弯曲能与种子方向，不能称连续薄片的网格收敛。':state.scenario==='fixedg'?'两片同 g，但目标面积不同，不能单独归因集中度。':'输入没有角向波数；这是实际求解选出的路径，二阶稳定性未评估。';
  return `${lead} 当前外缘主峰 A: ${a.status.visible_k??'低幅'} / B: ${b.status.visible_k??'低幅'}；峰值方差占比 ${fmt(a.status.peak_power_fraction*100,1)}% / ${fmt(b.status.peak_power_fraction*100,1)}%。混合主峰不等于规则花瓣数。`;
}
export function edgeEvidence(f,i){
  const s=f.status,c=f.config;
  return `<article><h4>${i?'B':'A'} · ${f.id} / 帧 ${f.fi}</h4><dl><dt>输入与实际加载</dt><dd>λ=exp(gρᵖ)，p=${c.p}，β=${c.beta}，seed=${c.seed}，${c.mesh.n}×${c.mesh.m}，${c.mesh.diagonal}。g=${fmt(s.g,9)}；q=${fmt(s.area_excess,9)}；目标面积=${fmt(s.target_area,9)}。新增目标面积的 ${fmt(s.outer_quarter_added_area_fraction*100,2)}% 在外侧 1/4 材料宽度。</dd><dt>一阶与几何</dt><dd>SciPy success=${f.success}；独立力通过=${f.force}，自由梯度∞=${sci(f.gradient)}（≤1e−7）；${f.stop}。${f.geometry}；当前${f.valid?'通过一阶与静态几何筛选':'仅诊断'}。非平面二阶稳定性未评估；没有接触响应。</dd><dt>尺度与宽谱</dt><dd>外缘 RMS=${fmt(s.rim_rms)}；原始主峰 k=${s.raw_spectral_peak}，峰值占比=${fmt(s.peak_power_fraction*100,2)}%；k≥6 功率占比=${fmt(s.high_band_power_fraction*100,2)}%。近乎平坦阈值 .001；unknown 的谱保留作诊断，不作为有效褶数。</dd><dt>能量</dt><dd>伸展 ${sci(f.energy[0])}；弯曲 ${sci(f.energy[1])}；不跨网格作物理能量排名。</dd></dl><div class="source-links"><a href="${f.archive}history.json">原记录与逐步输入</a><a href="${f.archive}history.npz">双精度坐标</a><a href="${f.archive}preflight.npz">预检与实际扰动</a><a href="../experiments/edge/FORMAT.md">定义</a><a href="../experiments/edge/RESULTS.md">实测反例</a></div><details><summary>完整配置、实际扰动与身份</summary><pre>${JSON.stringify({config:c,perturbation:s.perturbation,archive_sha256:f.run.archive_sha256},null,2)}</pre></details><pre>OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.edge.study run --spec experiments/edge/sampling.json --only ${f.id} --out outputs/edge-new</pre></article>`;
}
export function edgeSpectrum(frames){
  return `<h3>细尺度在外缘，内区留下什么？</h3><p>以下从同一实际帧的三个材料圈读取，不拟合相位或振幅。RMS 单位为初始外半径；主峰只描述谱，不能代替整个三维形态。</p><div class="reading-grid">${frames.map((f,i)=>f?`<article><h4>${i?'B':'A'} · ${f.id} / ${f.fi}${f.valid?'':' · 仅诊断'}</h4><div class="table-scroll"><table><thead><tr><th>材料半径</th><th>RMS</th><th>原始主峰</th><th>峰值占比</th></tr></thead><tbody>${f.status.radial_observations.map(r=>`<tr><td>${fmt(r.material_radius,2)}</td><td>${fmt(r.rim_rms)}</td><td>${r.visible_k??'低幅'}</td><td>${fmt(r.peak_power_fraction*100,1)}%</td></tr>`).join('')}</tbody></table></div><svg class="spectrum" viewBox="0 0 420 130" role="img" aria-label="${i?'B':'A'}外缘各频率方差比例">${f.status.power.slice(1,17).map((p,k)=>{const sum=f.status.power.reduce((s,v)=>s+v,0),h=sum?95*p/sum:0;return `<rect x="${20+k*25}" y="${100-h}" width="16" height="${h}"/><text x="${28+k*25}" y="122" text-anchor="middle">${k+1}</text>`;}).join('')}</svg><p class="caption">横轴 k=1…16，纵轴为外缘总方差比例（满高=100%）；完整谱在原记录。</p></article>`:'<p>此载荷缺帧，未补齐。</p>').join('')}</div><p>q=.06、p16、β=.00001 的混合路径有外缘细尺度与内圈低频背景，但换 seed、细步或加密网格会改变谱。ρ¹⁶ 生长带的 e-fold 宽度约 .0364，基础径向间距 .05，不能把一个网格宽的生长带外推为连续薄片的花边。</p><div class="source-links"><a href="../experiments/edge/README.md">实验与复算</a><a href="../experiments/edge/data/v1/index.json">全部对照与逐帧谱</a><a href="../experiments/edge/data/v1/figures/radial.png">材料圈高度 / 谱图版</a><a href="#view=ring&scenario=stability&stabilityID=map-b50u-s7">回到局部稳定性问题</a><a href="#view=nature">为什么还解释不了自然物？</a></div>`;
}
export function renderLocalEvidence(study,frames,element){
  const cases=[...new Map(frames.filter(Boolean).map(f=>{const c=f.stabilityStage?study.stability.get(f.stabilityID):stabilityCase(study,f);return [c?.id,c];}).filter(([,c])=>c)).values()];
  element.hidden=cases.length===0;
  patchEvidence(element,cases.length?`<h3>这几帧的局部二阶证据</h3><p>仅覆盖点名的 g=.18 源帧与实际修正坐标。2160 个自由 xyz，∥v∥₂=1，无质量权重；最低 Hessian 包含面内/面外耦合。解析矩阵、分色梯度差分独立最低谱、未分色方向曲率和双侧能量差分交叉复核。</p>${cases.map(c=>{
    const a=c.source_diagnostic,b=c.final_diagnostic;
    return `<article data-stability-id="${c.id}"><h4>${c.id} · 源帧 ${c.source.frame_index}，β=${c.source.beta}</h4><div class="table-scroll"><table><thead><tr><th>坐标身份</th><th>自由力∞</th><th>λ₁</th><th>λ₂</th><th>局部读法</th></tr></thead><tbody>${[['源帧',a],['驻点修正后',b]].map(([label,d])=>`<tr><td>${label}</td><td>${sci(d.free_gradient_inf)}</td><td>${sci(d.eigenvalues[0])}</td><td>${sci(d.eigenvalues[1])}</td><td>${d.curvature_status==='resolved_positive'?'可辨正曲率':d.curvature_status==='resolved_negative_direction'?'可辨负方向；源点有残余力':'软方向符号未分辨'}</td></tr>`).join('')}</tbody></table></div><p>最大单点位移 ${fmt(c.change.max_vertex_displacement,9)}；全坐标位移 L2=${fmt(c.change.displacement_l2,9)}；ΔE=${sci(c.change.energy_delta)}。能量变化小不保证坐标位置误差小。</p><p>${b.curvature_status==='resolved_positive'?`修正后 λ₁ 超过全矩阵经验尺度 ${sci(b.matrix_empirical_envelope)}，支持此网格、此状态的局部正曲率；不证明全局最低能。`:`三波 λ₁ 的正号低于未分色方向经验尺度约 2.4e−12，全矩阵尺度约 ${sci(b.matrix_empirical_envelope)}。除一个相位软方向外其余谱有可辨正间隙；软方向最终符号和高阶变化仍未知，不能称严格稳定，也不能据源点负号称真实平衡失稳。`}</p><div class="source-links"><a href="#view=ring&scenario=stability&stabilityID=${c.id}&g=.18">转动源帧 / 修正后坐标</a><a href="#view=ring&scenario=${c.id.includes('halfstep')?'step':'seeds'}&beta=${c.source.beta}&seed=19&g=.18">回到生长对照</a><a href="../${c.source.path}/history.json">源记录</a><a href="${STABILITY_BASE+c.id}.json">完整谱与修正迹</a><a href="${STABILITY_BASE+c.id}.npz">双精度坐标与向量</a></div></article>`;
  }).join('')}<p>经验尺度不是严格区间证明。四波和五波可局部正曲率，同时分别存在能量更低的三波。两条三波的相位软方向未定。稳定性身份不能从修正坐标倒灌给源帧，也不能扩展到加载全程、连续网格或实物。</p><div class="source-links"><a href="../experiments/stability/README.md">定义、独立复核与复算命令</a><a href="../experiments/stability/RESULTS.md">四例实测及数值极限</a><a href="../experiments/stability/REPRODUCIBILITY.md">跨线程复验</a><a href="../experiments/stability/data/v1/manifest.json">归档身份</a></div><pre>OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.stability.study verify --out experiments/stability/data/v1</pre>`:'');
}
