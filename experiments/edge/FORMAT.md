# edge.study/1 与 edge.browser/1

`data/v1/spec.json` 为设计冻结副本，`runs/<id>/history.json` 包含完整配置、平台版本、源码 SHA256、实际载荷/观测/退出/有效性，配套 `history.npz` 是唯一双精度求解坐标权威（`allow_pickle=False`）。每条路径只使用自己的配置和此前帧。

## 求解档案

沿用 `folds.history/1`：X[V,2]、F[M,3]、fixed、fixed_positions、material_angles[V]、boundary_inner/outer；P[T,V,3]、initial[T,V,3]、face_lambda[T,M]、gradient[T,V,3]；iteration_trace_i[Niter,3] 保存 Es、Eb、自由梯度∞。initial 是该步实际送入三维求解器的初态，不是上一帧的假副本。g=0 是实际平面松弛帧。

帧的 `load` 是配置 control 对应的载荷；`g` 总是实际求出的指数系数，`area_excess` 总是由逐面 λ 算出的总目标面积相对增量。`target_area` / `reference_area` 单位为初始外半径平方；`max_face_lambda` 是实际面采样的最大自然长度倍率，不能当成理论外缘 exp(g)。`outer_quarter_added_area_fraction` 为 ρ≥.75 的面上新增目标面积比例，零载荷为 null。

`preflight.npz` 用 p<i>_ 前缀保存每次近乎平坦预检的 P、initial、gradient、trace、values、vectors，JSON `preflight` 保存对应求解状态、全部已求最低谱、残差和完整能量中心差分。16 对起步，若最低簇触及谱尾则倍增。`perturbation` 记录 status、cluster_indices、cluster_coefficients、amplitude_l2、delta_energy、backtracks；实际自由高度扰动 RMS 为 amplitude_l2/√Nfree。指定 RMS 回溯后可能相同，必须看实际接受量。

`solver.success` 为 SciPy 返回值；`force_converged` 来自存档坐标重新求梯度的判据；`geometry` 为共享静态投影无交证书（含充分条件方法/容差/原因）；`validity.stability=not_assessed`。`failure` 若存在即排除可用形态，即使优化器报告 success。失败历程保存并停在失败步，不虚构剩余载荷。

## 浏览器包

`index.json` 内嵌全部 run.config、逐帧量化指标及 archive 相对目录与 SHA256（history.json、history.npz、preflight.npz），没有绝对路径。`geometry.bin` 是原始网格和实际帧，零损失导出；所有偏移按 byte，8 byte 对齐、小端、行优先。descriptor 含 dtype、shape、byte_offset、byte_length。

| descriptor | 类型 | 含义 |
|---|---|---|
| run.mesh.X | V×2, `<f8` | 原材料坐标 |
| run.mesh.F | M×3, `<u4` | 原拓扑及顶点 ID |
| fixed / boundary_outer | N, `<u4` | 固定点、按材料角排序的外圈 |
| fixed_positions | Nfix×3, `<f8` | 精确固定位置 |
| material_angles | V, `<f8` | 输入角，弧度 |
| run.positions | T×V×3, `<f8` | 全部原顶点实际坐标 |

```js
import {loadEdge,frameData,materialRim} from './browser.mjs';
const data=await loadEdge(new URL('./data/v1/',import.meta.url));
const f=frameData(data,'area-p16',2);
const rim=materialRim(f);
// f.positions, faces, X, outer, fixed, materialAngles; f.status 为当前实际帧
```

谱沿用 ring 的唯一分析实现：按材料角取 z，去均值，c=rfft(z)/N，内部频率 power=2|c|²，偶数 N 的 Nyquist 单计，k=0 置零，Σpower=RMS²。`peak_power_fraction` 为主峰功率占比，`high_band_power_fraction` 为 k≥6 的功率占比（只是描述量，不是门槛）。`visible_k` 在 RMS<.001 时为 null；无效帧仍可保存原始观察，但 `usable_visible_k=null`，绝不作为可用形态。`radial_observations` 给实际径向索引 m/2、3m/4、m 向下取整的材料圈谱，圈点全部来自档案。

`comparisons` 按明确的 g 或 area_excess 匹配实际存在的载荷；无交/力失败标记 `usable_pair=false`，低幅时不做外缘形状分类。其余沿用 ring 的 1024 角 Fourier 外缘对齐，尝试旋转、材料角反射、高度反射，分别保留幅度比和归一化形状距离；不拟合幅度。这是外缘观测，不是三维分支等价证明。不存在的载荷不插值。

## 检查和图版

`check` 重建材料网格、旋转对称 λ、离散目标面积、能量、梯度、原生证书、实际续算初态和种子扰动，重建 Hzz 用不同 LAPACK driver evx 核对供入的**整个最低谱**，并做完整能量差分。然后重建并逐字节比较浏览器包，核对源码和原档案哈希。通过只表示证据一致，结果无需达到某个 k 或某种几何状态。阴性/unknown 不会让诚实档案通不过审计。

`verification.json`、`browser-check.json`、`browser/report.json` 是数值审计、Node 直接 DFT、真实 Chrome 操作三条证据。`figures/provenance.json` 固定取帧 ID、归档哈希、index 哈希、相机和实际 xyz 比例：三维 x/y∈[-1.6,1.6]、z∈[-.65,.65]，box_aspect=3.2:3.2:1.3、elev31°/azim−64°、z 色域±.5。没有逐格放大、平滑或插入帧。浏览器同样采用正交相机与各轴相同长度比例，但不以数据范围自动缩放。
