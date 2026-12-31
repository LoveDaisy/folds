# 用几何弯曲定义重审局部附着反例

本目录是独立的后续实验，不修改 [attachment](../attachment/RESULTS.md) 的定义、数据或复算路径。研究结果与归因边界见 [RESULTS.md](RESULTS.md)，材料点、保存坐标与核验字段见 [FORMAT.md](FORMAT.md)。计算全部在本地，依赖仅来自 folds 仓与根锁定环境。

## 干预与不变项

保留旧半椭圆 `x=r cosθ, y=.85 r sinθ`、40×8 网格、w=.08、等总自然面积 `(1+q)A0` 和 F05/10×G05/10 四格。F 是位置固定段的**全宽** .5/1；配置中 `attachment` 是半宽 .25/.5，固定法向自由。G 独立指定生长参考边，并非额外固定。G 的改变同时抑制基部附近相对生长并将生长重分配到别处，不能拆成“只减少基部”。无重力、各向异性、自然曲率、厚度或接触响应。

输入和读数复用 `experiments.attachment.model` 与 `experiments.ear.model`，弯曲能只使用合入的 `folds.ruffle_patch_v2.PatchSheet`，版本名 `quadratic-patch-natural-v2`。保留旧 `Sheet` 作为显式对照。没有复制能量或修改共享求解器。

新能量是材料坐标二次拟合 Hessian 的法向投影及拟合残差惩罚，以材料顶点面积和自然面积权重积分。它不是旧无权重法向跳变 β 的重命名，也不是实物厚度标定。用 λ=1、`P=(x,y,.05x²)` 的已知二次曲面，在旧交替40×8网格上匹配弯曲能，固定 κ=0.000413788108396746。所有网格、连边、F/G、路径共用这个 κ，不按结果调参。[校准](diagnostics/calibration.json) 保存独立解析公式、不同方向、二次型、目标及加密结果；它们说明不存在通用的一一折算。β 仍是旧定义的2e-4。

40×8 的共同材料点先生成全部 seed7 的 σ=.002 高斯 z 扰动，再清零固定点，仅首个非零载荷施加一次；改F/G或连边不改变共同自由点扰动。seed43 为独立种子。80×16 加密保留全部329个重合粗材料点的原噪声，新点用该网格同seed的原始抽样；这是嵌套匹配的指定扰动，不是粗帧插值，未声称连续随机场或扰动谱收敛。实际全场和施加场均存档。步长控制把原 `0,.05,.10,.20,.30,.40` 每个区间二分；加密只做一级，不足以认证连续极限；本轮加密的非零帧静态无交检查均为unknown，保留数值读数但不列展示候选。细网格也改变多边形近似的材料面积和面质心采样；只在各自网格内严格匹配同q的面积比，不声称粗细网格绝对目标面积逐位相同。

## 求解、失败与展示边界

原算法对照直接调用 `folds.solver.relax`（SciPy L-BFGS-B）。由于新能量首步的条件数代价很大，另用已合入的 `folds.ruffle_solver_v1.relax`（`coordinate-block-gn-lbfgs-v3`）完成主矩阵与控制。第二算法对新旧能量成对运行，不混称完全同路径。共同选项保持旧值：ftol=0、gtol=2e-8、maxiter=24000、maxfun=32000、maxls=40、自由梯度验收1e-7。第二算法的线搜索与度量更新由该版本实现控制，并非SciPy maxls/ftol所能等价描述。力容差不通过即停止；几何unknown帧保留且可继续纯数值加载，但不被提升为有效展示或物理路径。原路径至多从失败末态清空内部历史重启一次，不加新噪声。原 SciPy 探索的成本剪枝、已封存失败与中断/未启动项见 [data/attempts.json](../../docs/PUBLIC_SNAPSHOT.md#封存合同与隐私)，不将未落盘的内存进度当成证据。

`display_valid` 原封保留旧的“力容差且静态无交证书”定义；**本目录的图面候选再要求**核心刚体对齐后所有面法向倾角≤60°、相邻二面角≤45°且对齐投影全局单射。该保守浅折范围用于限制展示，不参与能量、求解或背景符号判定。q=.40 的完整原坐标、数值反例与静态证书保留，但超出浅折闸的面不画三维图。实际图版使用共同 q=.05、同相机、正交投影、等 xyz 单位、无高度放大/平滑/补帧，仅作核心 proper Kabsch 刚体对齐；黑线标实际固定点段。每格实际目录、帧、来源和文件哈希见 [figures/provenance.json](figures/provenance.json)。失败或缺帧留空，F10-G05 的旧图格明确指向重启档案。

所有非平面帧二阶稳定性均为 `not_assessed`。背景二次特征值是位移拟合描述，非物理主曲率；同号不证明光滑杯，残差/二面角不证明可见褶数。静态证书只覆盖保存的零厚度三角面；unknown 不等于自交，也不满足展示条件。未验证求解试探或连续加载路径的防穿透、厚度间隙与接触响应；深折数值平衡不等于物理可达路径，跨解初始化也不构成物理路径。

## 从新目录复算和核验

在独立 folds 仓根目录执行，Python3.12.11。命令中的输出目录必须尚不存在。无需父仓、台账、绝对路径或网络数据；新结果不覆盖证据。

```sh
uv sync --locked --extra plot
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked pytest -q experiments/attachment_v2/
```

代表性完整路径（包括真实失败时的一次有界重启；第二算法通常约数十秒，平台不同）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment_v2.run --out experiments/attachment_v2/recomputed-one --case F05-G10-alt --algorithm coordinate-block-gn-lbfgs-v3
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment_v2.verify experiments/attachment_v2/recomputed-one
uv run --locked folds inspect experiments/attachment_v2/recomputed-one/F05-G10-alt
```

完整新模型四格×两连边、G10四组各自的半步/seed43/加密、以及G10四组旧能量同算法对照：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment_v2.run --out experiments/attachment_v2/recomputed-matrix --jobs 4 --algorithm coordinate-block-gn-lbfgs-v3
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment_v2.verify experiments/attachment_v2/recomputed-matrix
```

只重算原SciPy算法的失败探针（不重启，避免混淆交付中被中断的重启；此算法明显更慢）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment_v2.run --out experiments/attachment_v2/recomputed-scipy --case F05-G10-alt --no-restart
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment_v2.verify experiments/attachment_v2/recomputed-scipy
```

同 q=.40 的旧解→新能量跨初始化，以及主矩阵自身/另一连边的末态→同目标再优化：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment_v2.cross --out experiments/attachment_v2/recomputed-cross --new-base experiments/attachment_v2/metric-data --jobs 4
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment_v2.verify experiments/attachment_v2/recomputed-cross
```

跨初始化从源真实材料点坐标开始，使用**目标**连边、固定、生长参考与 λ；坐标一致才允许映射。不把旧面目标 λ 强行映射到另一种三角形，不加扰动，直接在共同末载荷进行局部优化。源为仓内相对路径/哈希/真实帧，审计实际初始坐标。`--new-base` 可换成刚复算的主矩阵；未取得的末态不会生成新解初始化任务。

读已交付证据、重算汇总/图版或校准，无需重新优化：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment_v2.verify experiments/attachment_v2/data
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment_v2.verify experiments/attachment_v2/metric-data
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment_v2.verify experiments/attachment_v2/cross-data
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment_v2.diagnose --out experiments/attachment_v2/recomputed-diagnostics
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment_v2.report experiments/attachment_v2/metric-data --out experiments/attachment_v2/recomputed-report.json
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked --extra plot python -m experiments.attachment_v2.plot experiments/attachment_v2/metric-data --out experiments/attachment_v2/recomputed-figures
uv run --locked python -m experiments.attachment_v2.seal
```

通用核验器检查实际记录与重算一致，不预设同号/异号或特定末态；接受迭代的下降与退出按各算法真实控制流核对，见 [ITERATION_CONTRACT.md](ITERATION_CONTRACT.md)。独立链路用边计数、标量线段投影和二分匹配重建输入；用不同SVD/最小二乘驱动和atan2重建背景/边带；调用已有独立稠密二次拟合标量能量并做方向差分核对梯度。测试故意改坏坐标、初态、目标、梯度、噪声、读数、算法和来源，必须拒绝。新复算在写出时以 `integrity.json` 绑定原始轨迹、完整配置和输入的字节，仍先独立做语义核验，不能靠重写摘要掩盖控制流矛盾。检查使用显式异常，`python -O` 不能移除核验。`--skip-geometry` 仅开发快检，交付报告使用完整几何核验。跨平台分支与末几位可能改变，承诺完整输入/预算/判据可回读，不承诺复算形态逐位相同。

加密扰动的额外混杂：原生成策略在同seed下从头为细网格抽样，再覆盖重合粗点，因而不同材料点可能复用同一随机数。F05-G10-alt-refined的1288个自由点只有1048个不同扰动值；这形成空间相关性，不能称新增点独立iid。历史坐标与扰动不改写，该敏感性对照同时包含此混杂。

### 跨机输入身份（当前核验器）

已注册实验的材料点、拓扑、固定点、目标场和扰动直接沿用封存输入，
κ 沿用一次校准的 binary64 值，不在另一台机器重新定义最后一位。
`frozen.py` 固定原 `manifest.json` 的 SHA-256，再用其中的摘要读取
`metric-data` 的原 `history.npz` / `inputs.npz` 和 `study.json`。
这份权威独立于待核验记录及其可重写的 `integrity.json`：即使候选就在
原路径，修改其字节也会被固定历史摘要拒绝。没有输入导出或重新签名入口。
未注册的小网格探针继续按原公式生成；核验器仍要求注册配置精确一致。

输入使用前仍重建全部字段，并用原独立边计数、线段投影、二分面积匹配
核对目标；噪声与拓扑严格一致。只有独立重建的派生浮点数允许误差：
单位半径坐标绝对 8ε（ε 为 binary64 机器精度），面积绝对 2e-17 / 相对
2e-14，距离绝对 3e-16 / 相对 2e-14，目标绝对 3e-14 / 相对 1e-14，
面积比绝对 1e-13；后四项沿用旧 attachment 独立审计尺度。
生产公式其他派生场重建绝对 3e-14 / 相对 2e-14。
校准的能量与 κ 复核绝对 1e-18 / 相对 2e-12，另以标量三角形法向差
及解析二次曲面公式交叉核对；原校准比值仍要求精确相等。
候选的坐标、λ、配置、来源摘要和实际初始化仍逐位核对，力阈值、离散判定、
失败重启和退出规则不变。以上误差预算不用于接受不同的输入或解。

原 manifest 及其历史源码摘要永久保留；`seal --write` 只生成独立的
`verifier-manifest.json`，默认 `seal` 同时检查原历史绑定与当前绑定。
历史数据、旧实验、依赖、凭据和图必须仍与原摘要完全一致；仅列明的本轮
源码/文档更新可由当前绑定接续。重写当前绑定不能接受改过的原数据。
`seal --write` 的旧来源/报告派生数值比较采用既有 `equal` 数值预算，
其字符串、布尔值、结构、文件摘要和面板来源继续严格核对。

独立验证平台 实测：已固定输入后，原 F05-G10-alt-legacy-restart 的 proper Kabsch
对齐证书只有 `projection_scale` 差 8.9e-16、
`min_normalized_projected_double_area` 差 1.1e-19。当前核验仅对这两个
重算摘要字段允许 64ε×max(1,|a|,|b|) 的绝对误差，覆盖 3×3 SVD、
单位尺度归一化与 2×2 行列式的舍入；状态、原因、方法、面编号、检查数、
`relative_tolerance` 等其他字段仍精确比较。证书算法和原阈值不变，
每次仍必须真实重算并得到相同离散判定，不能以摘要误差提升 unknown。
旧源跨初始化也直接核对固定历史 manifest 中的原 `history.json`、
`history.npz`、`inputs.npz` 字节；重新生成 source_ref 不能替换封存旧解。
四条加密路径24帧在 独立验证平台 重建二次拟合 SVD 算子后，梯度最大分量差
1.4562e-14（平衡附近的相消）。仅新模型的梯度**重算比较**绝对预算为
128ε≈2.84e-14，相对预算保持1e-11；旧能量仍用1e-14。
力与收敛判据仍从实际重算梯度按原1e-7裁决，不应用此预算。
图版来源核对仅让重算倾角（相对64ε）及上述投影摘要承受舍入；
实际来源、摘要、帧、标签、浅折布尔及其60°/45°规则保持严格一致。

复核修订：study 的完整校准对象与固定校准精确一致，容差仅用于校准内部
独立重建。精确数组统一比较 shape、dtype（含字节序）和 C 顺序元素字节，
因此符号零和等值不同 dtype 也拒绝，覆盖输入、初态、固定点及跨源。
legacy 派生产品恢复默认精确比较；报告只允许 initial_energy、
initial_force_inf、delta_energy 的独立重算预算、倾角舍入和
`equal_geometry` 明确列出的两个摘要量，其他原记录、配置、阈值均精确。
