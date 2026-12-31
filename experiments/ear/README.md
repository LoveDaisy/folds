# 局部附着薄片：边缘生长能同时给出卷边和杯形吗？

这是 `RESEARCH.md` 木耳问题与原笔记 §4.1 的一个各向同性薄片试验。只使用 `folds.energy.Sheet` 的同一套能量。输入只有半椭圆材料域、固定位置、自由边缘、生长带和离散 β；不指定杯形、开口、皱纹波数或自然曲率。自然观察出处及其边界见 [SOURCES.md](SOURCES.md)。本目录可从独立 folds 仓运行，不读取原笔记、父仓或台账。

结果及失败见 [RESULTS.md](RESULTS.md)。完整数据入口为 [data/v1/index.json](data/v1/index.json)；所有样本均保留，包括鞍形、近乎平坦与未收敛帧。浏览器所需的真实三维轨迹为各样本 `trajectory.json`，无需解压 NPZ、无需网页代码。图版在 [figures/](figures/)，数据字段见 [FORMAT.md](FORMAT.md)。

## 运行与独立复核

在 folds 仓根目录运行，Python 3.12.11，依赖锁定于根 `uv.lock`：

```sh
uv sync --locked --extra plot
uv run --locked pytest experiments/ear/ -q
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ear.audit experiments/ear/data/v1
```

复算全部组或一组（输出目录必须尚不存在；下列 `outputs` 是仓内被忽略的可重建目录）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ear.run --out outputs/ear-recomputed
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ear.run --out outputs/ear-one --case narrow
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ear.audit outputs/ear-recomputed
uv run --locked --extra plot python -m experiments.ear.plot experiments/ear/data/v1 --out outputs/ear-figures
```

`run --help` 列出所有 case。单组也是完整初始值问题：配置由 `run.cases()` 唯一定义，随历史嵌入。没有对前一组结果的求解依赖；先前组只供对照。每个样本保存初始噪声实际坐标，独立重算可比较力容差、形态描述和几何证书；极软分支的跨平台最后几位或分支选择不承诺逐位重现。图版不需要重算。主矩阵的运行时间与软件版本在历史中，测试不调用长时间生长扫描。

## 材料、附着与生长分区

长度单位是材料域的横向半径 1，没有标定为毫米；能量也是无量纲。材料点

```
x = r cos θ, y = 0.85 r sin θ, 0≤r≤1, 0≤θ≤π
```

构成**实心半椭圆扇片**，不是圆环，也没有生长导致的拓扑变化。常规网格 n=40 周向区间、m=8 径向区间，中心单独一个点，中心扇三角形和向外的交替对角线。输入角是材料角，不能从变形后的极角重建它。

在直径 y=0 上固定 |x|≤a 的所有顶点三维位置，常规 a=.25（实际固定宽度 .50）；扩大附着组 a=.50（实际宽度 1）。其余**拓扑边界边**全自由，包括直径两侧的尾段和整个椭圆弧。只固定位置，不固定法向。固定点共线，因此绕基部 x 轴转动是精确刚体零模，不是杯形。基部附近面并未被额外钳制，也不是实物木材的模型。

对每个面材料质心计算到所有自由线段的最短欧氏距离 d，排除两端均固定的附着边；附着端点同时是自由段端点，属于自由边缘的闭包。到无穷延长线的距离不可替代。生长律为

```
p_f = exp(-d_f/w)
lambda_f = exp(c p_f)
A_target = Σ_f A0_f lambda_f²
```

w=.08 和 .35；从附着段到自由边缘的距离分区在 `face_distance` 中。w 小意味着更集中的边缘增长。**每步用离散面积精确求 c**，令 A_target/A0=1+q，q=0,.05,.10,.20,.30,.40。两种带宽在同一网格、同一附着集合上每步的总目标面积相同，c 和边缘最大倍率不相同；它们不是“同 c”对照。目标面积是自然度规输入；实际三维面积一般与它不同，二者分开归档。网格细化改变了多边形近似面积，跨网格比较相同面积比，不能声称跨网格绝对面积逐位相同。

能量的 β=2e-4 是原型的**无几何权重离散参数**，不能直接解释为厚度。细化沿用 β，仅是这个离散模型的敏感性检查，不是连续材料厚度标定或网格收敛证明。

## 加载、镜像与干预

从完全平片开始，在第一非零加载步向所有自由顶点 z 加一次 iid 高斯噪声，σ=.002，seed=7。之后只用上一步实际三维末态续算，不再次加噪、不读未来帧。不按角度调制噪声，不在得到形态后挑选谱峰，也没有设置目标波数。

每种带宽共七组：原始 seed7、其噪声高度精确取反的镜像、seed19、seed43、扩大附着、56×12 网格细化、改为 backward 对角线。镜像是单独优化，不是把原结果反射后充数。换网格的 iid 噪声维数不同，故不是同一连续噪声场；细化证据同时包含离散化与初始分支敏感性。未对齐的逐点差异不可单独归因于网格。

首轮发现形态偏鞍形，故额外干预选择扩大附着范围。由于 d 排除附着边，改变附着也会改变自由边集合及生长场，这是附着几何与生长分区的联合干预；不能把差异全部归因于固定点数。两组仍逐步匹配总目标面积。没有添加方向偏置。自然曲率、各向异性或重力会改变共享模型约定，留作分开检验的下一轮，不在此处另造能量实现。

L-BFGS-B 采用共享 `relax`：ftol=0、gtol=2e-8、maxiter=24000、maxfun=32000、maxls=40，独立验收自由坐标梯度无穷范数≤1e-7。达到上限、线搜索失败和 SciPy success 各自保存；未达力容差时保存该帧并停止本组，不把失败末态带入后续载荷。所有非平面帧稳定性均为 `not_assessed`，未做非平面 Hessian，不因小梯度宣称稳定。

## 指标为何要分开

刚体去除只用于测量/静态图。对固定的材料核心（椭圆归一化 r≤.55 且 y≥.12）做 proper Kabsch 拟合，求当前三维核心到原材料平面的最佳刚体变换。这个操作不能压平弯曲；核心剩余高度 RMS 单独保存。原始 `P` 始终在实验室坐标中。`rigid_fit_rotation_deg` 是拟合转动矩阵中的绕基部轴角，报告附着转动而不是把它计入杯深。Kabsch 拟合是描述所选核心的姿态，不是每个点的真实弹性旋转场。

在刚体对齐的高度上，用材料面积集总权重拟合

```
z_hat = b0 + bx x + by y + bxx x² + bxy xy + byy y²
```

- `cup_depth`：椭圆外弧上 z_hat 顶点均值减核心 z_hat 顶点均值，有符号；不是最大 lab-z 高差。必须同时看二次矩阵 `[[2bxx,bxy],[bxy,2byy]]` 的两个特征值。异号即鞍形背景，深度再大也不能当作同向杯形。此矩阵描述材料坐标中的位移背景，不是非线性曲面的物理主曲率；同号也只是候选杯形描述，不能代替人的形态判断或稳定性检验。
- `rim_residual_rms`：外弧 z−z_hat 的 RMS；量化不能由全局二次背景解释的边缘高度，但不能单独证明反折或给出完整褶数。`rim_dihedral_rms_deg`：距自由边缘 d<.12 的相邻面中心平均距离带内，内部边法向夹角 RMS；同时报告内部带与最大角，避免把大尺度弯曲全部称为卷边。距离带固定，不随 w 改变。二者是不同的描述，不互相代替。
- `free_length_over_base_width`：当前**全部**自由边界边长度总和 / 指定基部宽度；不是投影轮廓长度。边缘与内部材料半径 r=.5、.75、1 的高度剖面保留在图中，原坐标可重做；开弧不做整圆 FFT，也没有以谱峰报告可见褶数或可靠波长。

单元探针分别用刚体转过的平面、二次碗、鞍面、镜像、三维交叉与分离三角形核对语义。只有同时出现有说服力的杯形背景和局部边缘变化，才能继续问两者能否被同一生长输入解释。本轮若只有鞍形，就应报告该反例。

## 几何与展示有效性

先用共享投影证书检查**刚体对齐后**的表面；与原始 lab-XY 证书分开保存。充分条件失败时用 `collision.spatial_certificate` 检查三维三角形：包围盒剔除后对无共享点的面用分离轴；共享顶点用严格通过该点的分离平面（必要时线性可行性求解，并重验几何余量）；共享边用原始 float64 坐标的精确有理数谓词判断：标量三重积给出的离面距离必须超过容差，否则只有包含该边的分离平面在两个对顶点均有足够对侧余量时才放行。归一化也用精确除法保留共面关系，不比较消去误差敏感的单位法向叉积。无法证明分离返回 unknown，不宣称已经自交。合成测试含共面重叠、非共面交叉、顶点接触与共享边/点。

`display_valid` 只表示已过力容差与本轮静态零厚度无交充分条件。失败/unknown 帧保留并明确列出 `invalid_reasons`，图版红字标记，浏览器不得把它展示为有效平衡。所有帧都没有接触响应、有限厚度间隙或连续加载路径无交证明；即便相邻末态均无交，中间迭代也可能互穿。三维证书是有容差的浮点充分检查，不是精确谓词库。

图版共用尺寸范围、正交相机、颜色范围和核心刚体对齐，黑线标附着段。没有插值中间形态、网格平滑、放大高度、加厚、补面或隐藏失败。对齐只改变观看姿态，不改变三角形。浏览器轨迹未对齐，方便独立检查刚体转动；展示方若对齐，必须使用同一算法并说明。

## 停机的有界重试

原始矩阵 `data/v1` 不因重试而更改。对达到力容差前停机的组，用完全相同的能量、边界、载荷与求解选项，在失败坐标处重启一次 L-BFGS-B（清空其内部近似 Hessian），不加扰动；达到力容差才继续下一载荷。仍失败就再次落盘并终止，不递归重试。独立历史在 `data/continuations-v1`，保留原始失败坐标、记录和源文件哈希。该操作检查求解器历史/预算的影响，不是新的物理干预。可以在主矩阵全部完成后复算：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ear.run --resume-from outputs/ear-recomputed --out outputs/ear-continuations
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ear.audit experiments/ear/data/continuations-v1
uv run --locked --extra plot python -m experiments.ear.plot experiments/ear/data/v1 --continuations experiments/ear/data/continuations-v1 --out outputs/ear-complete-figures
```

“同载荷重启一次”指从原矩阵失败末态启动一个新的有界历程；该历程每一后续加载步仍只有原定 24000 迭代预算，不再从它自己的失败末态重启。重试后的轨迹继承原先的非平衡路径，不是从头重做的一条独立种子实验。

`comparison.json` 从原矩阵及重启矩阵按真实 q=.05、.40 取数；同一载荷优先使用有效原帧，原帧不可用才取有效重启帧，没有就明确缺失/无效，不拿较低载荷替代。可用 `python -m experiments.ear.summarize experiments/ear/data/v1 --continuations experiments/ear/data/continuations-v1 --out outputs/ear-comparison.json` 重建。

## 杯形候选的后续检验

扩大附着的有界重启出现同向背景后，另加该输入的镜像和 seed43，仍为 iid 初始噪声、无方向偏置。它们有独立矩阵，未改写原先锁定的 14 组：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ear.run --matrix intervention --out outputs/ear-intervention
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ear.run --matrix intervention --resume-from outputs/ear-intervention --out outputs/ear-intervention-continuations
```

完整交付的入口为 `data/study.json`（四个矩阵及其角色）。一次重建所有检查、等尺度图版和匹配量化：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ear.audit experiments/ear/data
uv run --locked --extra plot python -m experiments.ear.plot experiments/ear/data/v1 --continuations experiments/ear/data/continuations-v1 --interventions experiments/ear/data/intervention-v1 --intervention-continuations experiments/ear/data/intervention-continuations-v1 --out outputs/ear-all-figures
uv run --locked python -m experiments.ear.summarize experiments/ear/data/v1 --continuations experiments/ear/data/continuations-v1 --interventions experiments/ear/data/intervention-v1 --intervention-continuations experiments/ear/data/intervention-continuations-v1 --out outputs/ear-all-comparison.json
```

`attachment-followup` 展示扩大附着的 seed7、独立镜像与 seed43 的最后实际帧；原始失败仍出现在 `restarts`，并未被候选图替换。合并图版与表格均标明实际载荷和重启来源。
