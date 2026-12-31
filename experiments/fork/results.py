"""Write the Chinese evidence narrative from exact paired measurements."""
import argparse
import json
from pathlib import Path
from folds.history import load
from experiments.ruffle.study import sha


def build(root,destination):
    root=Path(root);index=json.loads((root/'index.json').read_text());spec=json.loads((root/'spec.json').read_text())
    arms=index['runs'];common=arms['common']['frames'];fork=common[-1];inner=fork['inner_index']
    old=json.loads((root/'historical.json').read_text());common_meta=json.loads((root/'runs/common/history.json').read_text());first_q=next(f['load'] for f in common_meta['frames'] if f.get('preflight'));new_perturb=next(f['perturbation'] for f in common_meta['frames'] if f.get('preflight'));plane=json.loads((root.parent/'planar-v1/diagnosis.json').read_text())
    new_raw,_=load(root/'runs/edge');old_path=Path(__file__).resolve().parents[1]/'ruffle/data/v1/runs/refined';old_raw,_=load(old_path)
    same_npz=sha(root/'runs/edge/history.npz')==sha(old_path/'history.npz')
    if not same_npz:raise ValueError('fixed narrative requires byte-identical refined reproduction; inspect the new history instead')
    max_coordinate_difference=float(abs(new_raw['P']-old_raw['P']).max())
    def peak(f,t=.005,where=-1):return f['radial'][where]['local_maxima'][str(t)]['count']
    final={name:arms[name]['frames'][-1] for name in ('edge','broad')}
    if not all(p['candidate'] for p in index['pairs']) or (peak(final['edge'],where=inner),peak(final['edge']),peak(final['broad'],where=inner),peak(final['broad']))!=(4,16,4,4):
        raise ValueError('fixed narrative requires the verified candidate/peak comparison')
    out=['# 同一圈宽波，生长位置改变了后续细边\n',
         '先看 [同相机分叉图](data/v1/figures/fork.png)、[从平到宽波](data/v1/figures/emergence.png)、[原高度圈线](data/v1/figures/sections.png)；本地 `viewer.html` 可切换相同载荷、同一相机下的两条真实路径。图中 xyz 等比例，没有增高、平滑或插入帧。\n',
         f'本次从平片重算共同历史，在 q=.06 的同一已接受状态分叉；两侧网格、材料、实际扰动、初始状态、步长及求解方法相同，只改变后续径向生长分配。edge 固定宽带系数后加 rho³²，broad 继续 rho³。末帧 q=.12，显著性 .005 的内/外局部峰：edge **{peak(final["edge"],where=inner)} / {peak(final["edge"])}**，broad **{peak(final["broad"],where=inner)} / {peak(final["broad"])}**。这支持本路径上后续窄边生长促成更多外缘局部起伏的因果比较，不外推到全部扰动、网格或材料。\n',
         '## 实际历史与等面积\n',
         f'内材料圈是径向行 {inner}，r={fork["radial"][inner]["material_radius"]:.9f}；所有读数来自原顶点高度。共同保存载荷为 `{spec["common"]["loads"]}`，分叉后两侧均为 `{spec["branch_loads"]}`。共同前史每个数组及记录逐位相同；分支的每个 initial 与本侧前一 P 相同，没有再次播种。目标面积是 Σ A λ²，实际松弛面积不冒充目标面积。配对目标面积最大差 **{max(abs(p["target_area_difference"]) for p in index["pairs"]):.3g}**。\n',
         '| q | 路径 | g宽 / g边 | 目标面积 | 内/外局部峰 (.005) | 内/外主谱 k | 外缘 k≥8 RMS |\n|---|---|---|---|---|---|---|']
    for pair in index['pairs']:
        q=pair['q']
        if q<.06 and q not in (0,.01,.04):continue
        names=['edge','broad'] if q>.06 else ['common']
        for name in names:
            f=arms[name]['frames'][pair['frame']];ic=f['radial'][inner];rim=f['radial'][-1]
            out.append(f'| {q:.2f} | {name} | {f["g_broad"]:.7f} / {f["g_edge"]:.7f} | {f["target_area"]:.12f} | {peak(f,where=inner)} / {peak(f)} | {ic["dominant_k"] or "—"} / {rim["dominant_k"] or "—"} | {rim["fine_rms"]:.6f} |')
    out+=['\n[生长分布和读数图](data/v1/figures/growth-measurements.png) 使用实际逐面 λ；[全谱局部图](data/v1/figures/spectra.png) 与 index 中所有径向圈的完整谱可回读。主谱 k、k1..5/k≥8 频带能量和局部峰是三个不同量。高次谐波可以形成真实局部峰，不能仅凭高频能量或整数倍 k 声称独立失稳模态。\n',
          '## 细峰何时出现：阈值敏感性\n',
          '下面用周期高度峰的绝对 prominence（长度单位为外半径）计数，不把低 RMS 的主谱作为可见褶数。`.001` 是更敏感的读数；`.005` 到 `.05` 是要求核对的主要区间。\n',
          '| q | 路径 | .001 内/外 | .005 内/外 | .01 内/外 | .02 内/外 | .05 内/外 |\n|---|---|---|---|---|---|---|']
    for q in (.06,.08,.10,.12):
        for name in ('edge','broad'):
            f=next(f for f in arms[name]['frames'] if f['q']==q)
            counts=' | '.join(f'{peak(f,t,inner)}/{peak(f,t)}' for t in index['thresholds'])
            out.append(f'| {q:.2f} | {name} | {counts} |')
    out.append('\n相对 q=.06 已有的宽峰，edge 外缘出现更多局部峰的首个**保存**区间：\n')
    for t in index['thresholds']:
        base=peak(fork,t);fs=[f for f in arms['edge']['frames'] if f['q']>.06]
        first=next((f for f in fs if peak(f,t)>base),None)
        if first:
            before=arms['edge']['frames'][first['frame']-1]
            out.append(f'- 显著性 {t:g}：({before["q"]:.2f}, {first["q"]:.2f}]，局部峰 {peak(before,t)}→{peak(first,t)}。')
        else:out.append(f'- 显著性 {t:g}：到末个保存帧仍未超过分叉时峰数。')
    out+=['\n这些区间只是离散保存帧中的出现区间，不宣称精确时刻或中间形态。宽带对照和早期 edge 帧是保留的反例：相同目标面积、甚至已发生面外起伏，并不自动产生额外细峰。频带中的小量高频可能只是宽波的谐波，必须结合原高度圈线和显著峰计数。\n',
          '## 修正后路径与旧 refined\n',
          f'旧 refined 原档案保持不变，另用原实验审计回算，凭据 `data/v1/historical-verification.json`。本次主例从平片冷生成的 edge `history.npz` 与旧档案逐字节相同：**{"是" if same_npz else "否"}**，最大原坐标差 **{max_coordinate_difference:g}**。P、initial、λ、完整梯度和所有迭代迹全部在该 NPZ 中；来源与比较键见 `data/v1/reproduction.json`。因此该环境下主例没有因求解修正改变实际选路，配置/谱系/求解版本的来源记录仍分别保留；不外推跨后端或跨平台的逐位复现。\n',
          '| q | 旧 refined .005 内/外 | 新 edge .005 内/外 | 旧 refined .05 内/外 | 新 edge .05 内/外 |\n|---|---|---|---|---|']
    for q in (.04,.06,.08,.10,.12):
        f=next(f for f in arms['edge']['frames'] if f['q']==q);o=next(f for f in old['frames'] if f['q']==q)
        counts=[]
        for t in (.005,.05):
            counts += [f'{o["inner"]["local_maxima"][str(t)]["count"]}/{o["outer"]["local_maxima"][str(t)]["count"]}',f'{peak(f,t,inner)}/{peak(f,t)}']
        out.append(f'| {q:.2f} | '+ ' | '.join(counts)+' |')
    lo,hi=plane['bracket'];low=next(r for r in plane['probes'] if r['q']==lo);high=next(r for r in plane['probes'] if r['q']==hi)
    out+=['\n另一个完整独立历史见 [较密采样反例](COUNTEREXAMPLE.md)：q=.08 后为内四峰、外十二峰，q=.12 投影反折而被排除。其首次非零载荷 .01、实际扰动 RMS=.00125、负谱簇 8 维；主例为 .04/.0025/16 维。不能把差异单独归因于步长或修复，也不能跨历史补帧。严格单因素比较只在各自同源的 edge / broad 内部成立。\n',
          '\n## 平面先失稳，可见峰后保存\n',
          f'主例首个非零保存载荷为 {first_q:g}，实际接受扰动 RMS={new_perturb.get("actual_free_rms",0):g}，最低谱簇 {len(new_perturb.get("cluster_indices",[]))} 维。独立平面探针在 **q={lo:.10f}** 给出正高度曲率下界 {low["minimum_interval"][0]:.9g}，在 **q={hi:.10f}** 找到 Rayleigh={high["rayleigh"]:.9g} 的负方向；区间宽 {hi-lo:.9g}，早于首个非零保存载荷 {first_q:g}。全部角向块及误差界由另一链路回算（`data/planar-v1/verification.json`）。\n',
          '| 探针 | q | ±h 的独立标量能量差 (h=.001) | 独立中心曲率 |\n|---|---|---|---|']
    for label,row in [('正端',low),('负端',high)]:
        e=row['independent_energy'][0];out.append(f'| {label} | {row["q"]:.10f} | {e["plus_delta"]:.9g} / {e["minus_delta"]:.9g} | {e["curvature"]:.9g} |')
    out+=['\n同一方向还以 h=.0003/.0001 测量，原值存于 diagnosis.json。群对称投影只处理诊断平面舍入漂移，投影前后坐标、最大改变量和重新检查的完整自由力均保留。所有探针是独立诊断，不插入求解历史，不作为展示生长帧。没有证明正端到负端之间单调、没有给出连续薄片极限或精确临界载荷；正高度曲率只覆盖该离散平面分支的面外高度自由度，不等于完整稳定性。\n',
          '## 展示与证据边界\n']
    allframes=[f for name in ('edge','broad') for f in arms[name]['frames']]
    out.append(f'本次两分支 {len(allframes)} 个保存条目（共同前史重复引用，另有 common 原档案），其中 {sum(f["candidate"] for f in allframes)} 个通过展示筛选。最大自由力 {max(f["force"] for f in allframes):.4g}，最大面倾角 {max(f["max_face_tilt_degrees"] for f in allframes):.3f}°，最大相邻面角 {max(f["max_adjacent_angle_degrees"] for f in allframes):.3f}°。静态证书来自原曲面的单射 XY 投影；展示均为通过上述角余量筛选的单射投影图面。无连续路径/试探防穿透、有限厚度间隙或接触响应证明；不展示深反折/接触，非平面稳定性全部未评估。\n')
    out.append('完整来源、材料点、逐步输入、坐标、梯度、退出和改错拒绝测试见 [README](README.md)。深审计 `data/v1/verification.json` 不要求预设峰数或能量符号；字节封存不替代物理重算。真实浏览器的逐帧绘制与交互凭据在 `data/v1/browser/`。')
    Path(destination).write_text('\n'.join(out)+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--out',type=Path,required=True);a=p.parse_args();build(a.root,a.out)
