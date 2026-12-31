# 数据约定 · ring.study/1 / ring.browser/1

所有长度以初始外半径 1 为单位，内半径 .4。内圈只固定位置、法向自由，外缘自由。ρ=(r−.4)/.6，逐面的自然**长度**倍率为 `exp(g*clip(rho_centroid,0,1)^3)`；r 是原材料面质心半径。边界与材料角来自输入，不能按变形后的极角重新识别。模型和共享档案细节见 [MODEL](../../docs/MODEL.md) 与 [CONTRACT](../../docs/CONTRACT.md)。

## 复算档案

`sampling.json` 是采样计划，`data/v1/spec.json` 是该轮冻结副本。每个 `run` 含唯一 ID、group、β、seed、网格、严格递增的完整 g 序列和扰动自由高度 RMS。`source` 仅用于仓内已有证据。

新增 `runs/<id>/history.json` 与 `history.npz` 使用 `folds.history/1`，保留全精度 `X, F, fixed, fixed_positions, material_angles, boundary_*`，每载荷的 `P, initial, face_lambda, gradient` 和迭代标量迹。`initial` 是进入三维松弛的实际坐标；它与前一步 `P` 不同的原因在 `preflight` 和 `perturbation` 中。各帧保留 success、force_converged、实际能量、梯度、选项、退出原因。失败也归档，随后停止。

`preflight.npz` 只补充本轮平面预检，字段 `p<i>_P / initial / gradient / trace / values / vectors` 对应 history 帧 i。P 是当前载荷下单独求解的面内平衡，不是三维结果清零；initial 是前一个加载帧。vectors 的行为 mesh.free，列为按升序最低 12 个欧氏节点高度单位特征方向，不含质量矩阵。JSON 中记录索引前缀、谱、残差、求解器和完整能量中心差分。扰动簇系数与回溯幅度可在这些向量上复算，未指定 Fourier k。预检只为加载选取降能方向；非平面末态未计算完整 Hessian。

`code_sha256` 标识实际生成时的共享能量/网格/求解器/稳定性/历史/几何、实验驱动及 uv.lock 内容。`manifest.json` 标识派生导出版本和文件哈希。重建结果的新哈希应与它自己的实际文件对应，不要求旧压缩容器的字节一致。

## 浏览器展示包

`map.json` 与 `geometry.bin` 可由任意静态文件服务读取，不需 NumPy 或服务器求解。随附 [browser.mjs](browser.mjs) 只负责读取和材料外缘实测；不建立网页。JSON 不嵌三维坐标，二进制也不丢材料 ID。所有偏移为 byte，8 字节对齐，小端。descriptor 含 `byte_offset, byte_length, dtype, shape`，dtype 为 `<f4`、`<f8`、`<u4`，行优先连续排列。

| 路径 | 形状/类型 | 语义 |
|---|---|---|
| meshes[key].X | V×2, f64 | 原始材料平面 |
| meshes[key].F | M×3, u32 | 原始 CCW 面顶点 ID |
| meshes[key].fixed / outer | Nfix / Nouter, u32 | 固定点；按材料角排序的外圈 |
| meshes[key].material_angles | V, f64 | 全部材料点的输入角，弧度 |
| runs[i].positions | T×V×3, f32 | 全网格每载荷实际三维坐标；未经重网格化 |
| runs[i].frames[j] | JSON | g、RMS、均值、峰谷差、谱、相位、能量、退出与有效性 |
| cells[i].members | run ID + frame | 同一 β,g 的全部协议与种子选择 |
| comparisons[i].frames | JSON | 同载荷路径/敏感性对照 |

`runs[].config` 内嵌完整输入。`archive` 相对**map.json 所在目录**，配套 `archive_sha256` 可追到完整双精度证据。mesh key 是材料域与连通性内容摘要前 16 位；同尺寸不同对角线必为不同 key。每条路径报告从 double 到 float32 的实测最大坐标误差，审计要求 <1e-6。浏览器谱记录由双精度求得；从 f32 重算有记录在 `browser-check.json` 中的舍入差。

```js
import {loadRingMap, frameData, materialRim} from './browser.mjs';
const map = await loadRingMap('./data/v1/'); // URL 必须以 / 结尾
const cell = map.index.cells.find(c => c.beta === .0002 && c.g === .18);
const member = cell.members.find(m => m.run === 'map-b200u-s19');
const frame = frameData(map, member.run, member.frame);
const rim = materialRim(frame);
// frame.positions / faces 可直接送进三维绘图；frame.status 提供有效性。
// 切换 run 后遍历 run.frames 即加载全过程；g 不代表物理时间。
```

网格谱可独立核验：按 outer 提取 `P[id,2]`，去均值，`c=rfft(z)/N`。k=1…N/2−1 的 variance power 为 `2|c|²`，偶数 N 的 Nyquist 为 `|c|²`，k=0 置零；所有 power 之和等于 RMS²。amplitude 为对应的单余弦振幅，phase_radians 为复系数辐角。外圈均值高度独立保存，不能算入起伏。相位仅在有足够模态功率时有意义。

RMS<.001 时 `visible_k=null`，raw_spectral_peak 只是噪声诊断。超过阈值的 k 是主谱峰，`peak_power_fraction` 给出其代表性，不能把混合波形简化成唯一褶数。`resolved_wave` 表示通过力容差、固定点、有限性和静态几何证书且超过观测阈值；不表示稳定性证明。`failed_or_unverified` 的具体原因由 force、geometry、stop_reason 分别解释，不能默默纳入有效平衡。

## 相位、镜像、振幅与路径

对两条**可见**外缘波形，分别去均值并 Fourier 重采样到 1024 个角，最大化循环互相关，同时尝试材料角反射与高度反射。不做振幅拟合。保存实际 shift、两个反射、原 RMS 及其比、对齐后的有量纲 RMS 距离，以及归一化形状距离 `sqrt(2−2|corr|/(RMSa RMSb))`。相移分辨率为 2π/1024，故微小残差不宜过度解释；高 k 对同一相移误差更敏感。

`different_visible_k` 是实测主模态差异；`same_k_different_rim` 表示同主峰但形状仍有差异；`same_k_similar_rim_up_to_symmetry` 采用形状距离<.1 的描述阈值。这个阈值可由读者改判，不是理论分支判据，更不能证明整个三维表面等价。低振幅参与时不做形状或相位分类。共同 g 的每一帧分别比较，因此即使末态近似，也能看到振幅和加载路径是否分歧。敏感性比较只对本轮 map seed7，网格变化的能量数值不作同一连续材料的能量排名。

## 图版

`figures/provenance.json` 给出源 map 哈希、全部取帧 ID、相机、坐标范围、颜色范围和图版哈希。所有三维图共用 x,y∈[−1.3,1.3]、z∈[−.65,.65]，box aspect=2.6:2.6:1.3，视角 elev=31°, azim=−64°，符合真实长度比例。红蓝为实际 z，不参与求解，不按每格独立归一。RMS 与谱均由实测网格计算。
