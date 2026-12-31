# 固定范围 × 指定生长分区：木耳薄片的交叉干预

本实验拆开 [ear 的联合干预](../ear/RESULTS.md)。结果与归因边界见 [RESULTS.md](RESULTS.md)，全部组的入口为 [data/study.json](data/study.json)，逐载荷取数与原 v1 核对为 [comparison.json](comparison.json)。只使用 `folds.energy.Sheet`，复用 ear 的半椭圆、求解选项、核心刚体对齐、背景／边缘测量和静态几何判据。

四组在相同材料点和三角形上，独立选择：

| 组 | 实际固定段宽 F | 用于指定生长分区的参考附着宽 G |
|---|---:|---:|
| F05-G05 | .5 | .5 |
| F05-G10 | .5 | 1 |
| F10-G05 | 1 | .5 |
| F10-G10 | 1 | 1 |

F 只决定直径上固定哪些顶点的三维位置（法向自由）；G 只决定哪些材料边界线段进入距离计算。`attachment`、`growth_attachment` 是相应**半宽** .25 或 .5。交叉两组的 G 是人为指定的生长参考边集，**不是实际天然自由边距离**，也不是额外力学边界。实际自由边与参考生长边分别归档。对角两组才与 ear 的天然自由边距离定义一致。

材料域 `x=r cosθ, y=.85 r sinθ`，`0≤r≤1, 0≤θ≤π`，是实心半椭圆。主网格 40×8，329 个点、600 个面。横向半径为长度单位，无毫米标定。β=2e-4 是原型无几何权重的离散参数，无厚度解释。保持 w=.08，只改 F/G，不改各向同性能量或加自然曲率。

对每个面质心到 G 指定参考线段的最短欧氏距离 d，使用 `p=exp(-d/.08)`、`λ=exp(c p)`。每步独立求 c，严格匹配 `Σ A0 λ² / Σ A0 =1+q`，`q=0,.05,.10,.20,.30,.40`。所有面 p>0，没有硬性“生长／不生长”二值分区；G 的参考排除掩膜、连续 p/λ、面距离和面积同时保存。改变 G 既减少基部附近相对生长，也通过 c 将目标面积重新分配到其他区域，不能把该干预简化为“只把基部某些面设为不长”。实际三维面积另行测量。

## 扰动、路径与有界重启

在每种网格上先按全部材料点 ID 生成 seed7 或 seed43 的 iid 高斯 z 噪声，σ=.002；然后才把实际固定点上的扰动清零。只在首个非零载荷加一次，此后用上一步真实坐标续算。因而四组共同自由材料点的初始扰动**逐点相同**，不会因固定点数量变化错位。镜像组取完整噪声场精确反号，独立求解。backward 对角线组保留同一 X、seed7 和每点噪声，仅改连边；不把网格变化和新噪声混在一起。

每步使用 ear 原选项：ftol=0、gtol=2e-8、maxiter=24000、maxfun=32000、maxls=40。独立验收自由梯度无穷范数≤1e-7；SciPy success 独立报告。未达力容差即保存并停止原历程。每条原历程至多从失败末态重启一次 L-BFGS-B，在同一载荷清空内部近似 Hessian，不加噪；之后逐步仍是同一预算，第二次失败终止。重启保留相对源路径、源坐标文件哈希、原帧索引及载荷索引，原档案不改写。

完整研究包括四个基础组、四个独立镜像、四个 seed43 及四个 backward 对角线组。后四组是在发现 G 单独改变也可产生同向背景后追加的代表性离散检验，完整四格均保留，未只测成功组。本轮没有细化网格；不能声称连续网格收敛。旧 ear 与新研究的输入和路径逐项核对见 `comparison.json:legacy_input_path_checks`。旧 ear 只对自由点抽随机值，故**同 seed 也不是本轮的逐点同扰动**。旧档案用于联合解释和反例，不混入本轮四格效应差。

## 测量与显示

背景、rim 残差、实际自由边附近二面角、基部转动直接复用 ear。背景二次矩阵异号为鞍形，同号只是位移背景描述，不是物理主曲率、稳定性或自然木耳的自动分类。边缘残差不能单独证明反折、可见褶数或波长。

额外的 `common_band_dihedral_rms_deg` 始终用窄参考附着的材料距离带 d<.12，保证四格二面角比较的尺子不随 F 或 G 移动；`rim_dihedral_rms_deg` 仍按各自实际自由边集合测量。两者均报告。公共带只用于测量，不影响能量或求解。

图版全用 ear 的 proper Kabsch 核心刚体对齐、同一几何范围、z 色标、正交相机，黑线标实际固定段。没有高度放大、平滑、加厚、补面或插值帧。原始三维轨迹始终为实验室坐标。每张三维图都能在 [figures/scale.json](figures/scale.json) 回查数据目录、样本、帧和真实载荷；缺帧留空，不用较低载荷替代。失败图标红保留。

全部非平面帧二阶稳定性为 `not_assessed`，没有非平面 Hessian。静态零厚度无交充分检查先在刚体对齐的投影上进行，失败后使用 ear 三维三角形证书；lab-XY 投影证书分开归档。unknown 不等于发生自交，也不能用于有效展示。没有接触响应、有限厚度间隙或优化／连续加载过程的无交证明。

## 运行与复核

在独立 folds 仓根目录，Python 3.12.11，使用根锁定环境；无需父仓、原笔记、台账、网络或绝对路径：

```sh
uv sync --locked --extra plot
uv run --locked pytest experiments/attachment/ -q
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment.audit experiments/attachment/data
```

`audit` 重新检查三维坐标、实际逐步加载、重启来源、能量／梯度、指标及所有几何证书，也联合运行旧 ear 的全量审计。独立链路从三角面边计数重建边界，以线段投影重算距离，用二分法独立重算逐步 λ 和目标面积；不把某一种形态、符号或镜像误差预设为验收答案。`--skip-geometry` 只供开发快速检查，最终审计不使用。

完整复算（每个输出目录必须尚不存在，运行量约十余分钟，依机器而变）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment.rebuild --out experiments/attachment/recomputed --plot
```

它依次重建三套矩阵及各自有界重启、比较表、图版并做全量审计。复算产物仍位于本实验目录；不要提交重复数据。极软分支和优化停机可能随平台最后几位改变，承诺可重算的输入／判据／预算，不承诺逐位形态相同。

也可只重算指定组或四格：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment.run --out experiments/attachment/recomputed-primary --matrix primary
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment.run --out experiments/attachment/recomputed-restart --resume-from experiments/attachment/recomputed-primary
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.attachment.audit experiments/attachment/recomputed-primary
```

`--case F05-G10` 选择单组；`--matrix controls` 或 `diagonal` 选择完整控制矩阵。只从已存在完整矩阵的 `index.json` 选择失败原历程做一次重启。

从已交付数据重建汇总和图版，不必求解：

```sh
uv run --locked python -m experiments.attachment.summarize experiments/attachment/data --out experiments/attachment/comparison-recomputed.json
uv run --locked --extra plot python -m experiments.attachment.plot experiments/attachment/data --out experiments/attachment/figures-recomputed
```

数据字段见 [FORMAT.md](FORMAT.md)。`manifest.json` 绑定数据、图版、文档、源实现和环境锁，审计报告排除在外以避免自引用。所有展示数据来自真实保存的求解末态，不提供网页或合成过渡动画。
