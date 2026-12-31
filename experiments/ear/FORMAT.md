# Ear 数据约定 v1

本目录不另造薄片能量或基础历史格式。`history.json` + `history.npz` 仍为根 `docs/CONTRACT.md` 的 `folds.history/1`；本实验输入 schema=`folds.ear.config/1`，实验附加契约=`folds.ear/1`。`model.py:Config` 与 `run.py:cases()` 是唯一配置来源。JSON 无 NaN/Infinity，NPZ 不含 pickle。

`data/v1/index.json` 的 schema=`folds.ear.matrix/1`，`cases` 按生成顺序列出 case、完整配置、逐帧记录和耗时。每一 case 的数据互相独立，固定 ID 即材料点 ID，三角形的连接关系整个历史不变。

## 浏览器轨迹

每组 `trajectory.json` schema=`folds.ear.browser/1`，是未压缩标准紧凑 JSON，数值以完整 float64 可回读精度输出；用已有静态文件服务 `fetch(url).then(r=>r.json())` 或浏览器文件读取 API 即可读取，无 NumPy、求解器、网页框架或外部路径依赖。本交付不含网站。

| 字段 | shape / 语义 |
|---|---|
| `config` / `software` | 输入版本、网格、seed、mirror、单次 iid 扰动尺度、β、w、完整计划载荷；folds/Python/NumPy/SciPy 版本 |
| `X` | V×2 原材料坐标 |
| `F` | M×3 CCW 三角形，零基索引，无三角形加厚 |
| `P` | T×V×3，每个实际保存载荷末态的原始实验室坐标；加载进度不等于物理时间 |
| `fixed` / `fixed_positions` | 固定点 ID 与 Nfix×3 固定位置 |
| `free_edges` / `fixed_edges` | 各 E×2 有向材料边；两集合合并为完整拓扑边界。free 边可能包含一个固定端点 |
| `rim` | 沿 θ=0→π 排序的椭圆弧材料 ID；它不是全部自由边缘 |
| `face_area0` / `face_distance` | M，初始面积与质心到自由线段的最短材料距离 |
| `face_lambda` | T×M，实际逐面自然**长度**倍率；自然面积为 `sum(face_area0*face_lambda[t]**2)` |
| `frames` | T 个完整 JSON 帧记录，与 history.json 一致；包括分项能量、停止原因、指标、证书和无效标记 |
| `source_history` | 同目录 `history.npz`，含 full gradient、actual initial 和完整每迭代标量迹 |

初始无生长平片就是帧 0；若中途失败，T 小于 config.area_excess 的计划长度，不补齐、不插值。渲染必须检查每帧 `display_valid` 和 `invalid_reasons`。`true` 不表示稳定或存在接触模型；`false` 的帧可作带醒目标记的诊断样本，不可作有效平衡展示。

## 逐帧记录

- `area_excess`、`growth_amplitude`、`target_area`、`target_area_ratio`：实际输入加载 q、归一化求出的 c 与自然面积。`actual_area` 在 `ear_observation`，二者不可混淆。
- `solver`：共享求解器的 success、status、message、迭代/求值数、Es、Eb、完整自由梯度无穷范数、`force_converged`、`first_order_only` 或 `unverified`，及实际选项。SciPy success 与独立力容差分开。
- `ear_observation`：README 定义的核心对齐/杯背景/边缘残差/法向转角/实际面积/边长指标。`quadratic_eigenvalues` 升序；`bowl_same_sign` 仅做乘积正号判断，没有可见性、真实性或稳定性含义。近乎平坦值须按尺度解释。
- `geometry`：共享历史自动记录的**原始 lab XY 投影**证书；`ear_geometry`：核心对齐后的投影证书，必要时退到三维 SAT 证书。每个记录都说明方法和作用域。
- `validity`：固定点误差、有限性、contact=`not_modeled`、stability=`not_assessed`。本轮 `stability` 始终未评估。
- `display_valid`、`invalid_reasons`：力未收敛 `force_not_converged`，几何未能认证 `intersection_unresolved`。unknown 不是自交成立。

## 独立核对路径

从 JSON 的 X/F/边界核对拓扑、自由边与附着段；由 face_distance/w/c 重建 λ，再求实际目标面积。由 P 重新求面积、Kabsch 姿态、杯背景、边缘残差和夹角；从 NPZ 的 initial 复核 seed 与镜像单次扰动，gradient 回到共享能量导数，iteration_trace_i 对照停止记录。

`audit.py` 重新构造所有输入，检查边界集合、扰动协议、每帧增长/能量/梯度/指标、几何证书、JSON/NPZ 一致性、失败即停、镜像误差与清单哈希；它不是第二套能量，也不把档案一致性等同于局部极小值。独立语义探针在 `test_ear.py`，共享能量有自己的白盒导数/对称性回归测试。

`manifest.json` 使用仓根相对路径和 SHA256 绑定全部数据、关键源代码与共享实现/锁文件。没有绝对路径。`figures/measurements.csv` 是逐帧量化对照；`figures/scale.json` 记录全图共同尺度与相机。只读审计结果在 `audit-report.json`，人为解释在 `RESULTS.md`。修改源代码后需明确新版本或重新生成清单；复算结果写新目录，不覆盖本轮证据。

## 同载荷重启来源

`data/continuations-v1` 是独立矩阵，使用同一配置 schema。历史 `extra` 与浏览器 `provenance` 另存 `restart_load_index`、`source_matrix`、`source_case`、源 `history.json`/`history.npz` 哈希、`source_P` 与 `source_record`。前者是计划载荷列表下标，不是本次局部帧下标。重启帧 0 直接从 source_P 在该载荷求解，不再加噪；后续局部帧接续实际计划载荷。每个源矩阵为同一 data 目录下的兄弟目录，读取/审计没有仓外依赖。浏览器独立播放只需本 JSON，源信息已嵌入。源路径标识只用于溯源，不是外网或绝对路径。

原始矩阵没有 provenance 或为 `{}`。图版 `restarts` 并排保存失败源末帧与重启历程最后可用帧，每格标明真实 q；如果两格载荷不同，不以两格的形状差直接声称附着或生长效应。最终量化比较只选相同 q 且力/几何过闸的帧。

## 研究集合入口

`data/study.json` schema=`folds.ear.study/1`，`matrices` 列出 `directory` 与 `role`：原始 14 组 `v1`、其失败组有界重启 `continuations-v1`、扩大附着候选的镜像/seed43 `intervention-v1`、其失败组有界重启 `intervention-continuations-v1`。每个矩阵仍使用同一 `folds.ear.matrix/1`，每个 case 单独的 JSON 可直接播放。文件名不包含外部依赖。

`audit data` 除逐矩阵重算外，还跨矩阵核对扩大附着原组与独立镜像的实际载荷序列和逐点反射误差，并重新构造完整 `comparison.json`。候选背景同号不是稳定性或审美判断；请同时读 `RESULTS.md`、残差和实际三维表面。
