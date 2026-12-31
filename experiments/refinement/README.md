# 扇叶的有限网格挑战

以 `experiments/overfold/data/v3/narrow` 的指定输入为基线，从平片重新计算
144×42 网格的一条窄带路径。只改变 `mesh.n,m`，不移植旧变形、不插帧、
不换 seed、不增加求解预算。能量、保护、求解、逐次试探回放和独立核验均直接调用
`experiments.overfold`。本目录不提供第二套求解器或凭据系统。

交付读数与结论见 [RESULTS.md](RESULTS.md)。原始档案在 `data/v1/narrow/`，
每帧的实际坐标、输入、梯度、平面谱、优化 trace、试探拒绝及接受链均保留。
`data/v1/comparison/` 的 PNG 只画通过完整回放、独立核验和力阈值的真实帧；
相同 q 不存在或未通过时直接拒绝，不选最近帧。
`material-detail.png` 固定追踪旧 q=.24 的最大夹角材料位置，以材料坐标半径 .22
选取原始整三角面；不跟随新极值移动，不把空间位置变化误报为同一折的保持。

## 复算与只读核验

Python 3.12；先在仓库根目录执行 `uv sync --locked --extra plot`。
所有计算命令都在 Python 启动前设置单线程 BLAS/OMP。以下示例只依赖本仓；
每次用 `mktemp` 创建独占父目录，`--out`、`--work` 子路径保持尚不存在，
输出不写入已交付 `data/v1`。无需父仓或特定任务 ledger。

`data/v1/cost-probe.json` 保存计算前的平片成本探针。可用以下命令在新文件复测：

```sh
set -eu
refinement_cost=$(mktemp -d "${TMPDIR:-/tmp}/folds-refinement-cost.XXXXXXXX")
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.refinement.cost --out "$refinement_cost/cost.json" --work "$refinement_cost/work"
```

这里只测三次静态平片 guard+energy 和一次预条件构造；深折保护、实际迭代数和
平面谱求解不包含在单次探针中，不能用探针保证总耗时。

只读核验已交付的原始证据（不重写 `replay.json` 或 `audit.json`）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked --extra plot python -m experiments.overfold.audit experiments/refinement/data/v1/narrow
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked --extra plot pytest -q experiments/refinement experiments/overfold
```

完整新目录复算，`--out` 和 `--work` 必须尚不存在。编译产物和完整回放的临时副本
写入临时父目录；命令最后间接出图，必须启用 `--extra plot`。
不要把已交付 `data/v1` 传给写入命令。

```sh
set -eu
refinement_new=$(mktemp -d "${TMPDIR:-/tmp}/folds-refinement-new.XXXXXXXX")
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 TMPDIR="$refinement_new" uv run --locked --extra plot python -m experiments.refinement.study --out "$refinement_new/result" --work "$refinement_new/work"
```

该命令严格依次调用原 `simulate → replay → independent`，最后生成对比图。
回放重建每一个试探、拒绝、接受和终止记录，逐事件比较，并逐数组精确比较；
独立核验使用参考能量/梯度、静态几何以及第二 LAPACK driver 的平面谱。
深折的非平面 Hessian 没有计算，稳定性始终为 `not_assessed`。

从已有核验档案生成新的对比目录，先在临时字节副本上复用原 `independent()` 重算完整独立报告，并与原 `audit.json` 逐字段相等核对，
缺失或错误的能量、力、谱、静态结果均拒绝出图。输出绑定已核对报告的摘要，绘图前再检查其未变。
不会重写任何源档案或依赖 overfold 的 README/总清单固定字节。临时副本自动删除；下例用 `TMPDIR` 将副本限制在本次临时父目录内：

```sh
set -eu
refinement_plot=$(mktemp -d "${TMPDIR:-/tmp}/folds-refinement-plot.XXXXXXXX")
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 TMPDIR="$refinement_plot" uv run --locked --extra plot python -m experiments.refinement.compare experiments/refinement/data/v1/narrow --out "$refinement_plot/comparison"
```

完整回放或 `--independent` 会写凭据，所以对已交付档案重新执行这两步时，
应先将待复核档案复制到独占临时父目录下的新子目录，再对副本执行原 `experiments.overfold.audit`；
不把旧三臂复制进交付树。重绘只为每次核验在自动清理的临时目录保存六个输入文件的字节快照；
所有旧对照的源文件均从仓内 `overfold/data/v3` 只读取得。

## 比较语义

两窄带先检验除了 n、m 以外的 run 输入严格相同，再按 q 精确配对。
同一 q 的 96×28 `spread` 与 `relinked` 是既有量级参照，不是额外加密臂。
每幅图共享相机、xyz 等比例和全体面板的坐标范围；颜色仍为实际高度，
珊瑚色为实际三角面法向 z<0。所有曲面顶点/面均是历史原数组。

物理读数来自原 `measure`：相邻实际三维面法向夹角的 95/99 分位与最大值，
翻面参考面积及共边连片、面形状质量、奇异值、独立静态间隙。面积以各网格
自身的材料三角面积加权；面数不能跨网格直接作面积比较。
旧急折邻域另报所选材料面积、朝下面积比例，以及两面材料质心的平均位置在该圆盘中的
实际相邻面夹角 95 分位/最大值。图中采用同一圆盘的面质心筛选整面，保留原顶点。
首次实图发现新极值沿材料位置向内迁移后，补充半径 .06/.12 的旧位置核心读数，
与原 .22 上下文圆盘并列。`readings.json` 同时给出每帧全局极值相对旧位置的
材料距离；较大圆盘同时包含两个极值，不能据其最大角相近声称同一折保留。

另在外缘 `boundary_rim` 的**材料弧长**上放置 1000 个中心，距两端各 .25，
取固定半窗 h=.06/.12/.24。设实际折线上的三维点为 p(s)，
u=p(s)−p(s−h)、v=p(s+h)−p(s)，报告 `RMS(|(v−u)/2|)`，以及
`atan2(|u×v|,u·v)` 的平均和 95 分位。这是材料半径 1 下的无量纲长度/角度，
保留 xyz 全部坐标，包含平滑曲率且不等于褶数。诊断采样仅在线性三角网格的
实际边段上求点；绝不把采样点用于显示或补造载荷帧。采用 Owner 的 scale-v3
探针尺度，但算法在本目录可独立运行，不依赖 scratchpad。

网格的几何边界、面质心距离场及节点软化场重新采样，按各自求积面积重定幅，
保持相同 q（相同相对目标面积，绝对离散材料面积略有差别）。交替对角策略相同，
细化后不保证旧节点/边嵌套。最低负特征子空间也改变；同 seed/RMS 不意味着
同一材料扰动或同一平衡分支。本实验同时承受离散取样与分支混杂，不能单独
分离二者。任何结果均只是有限网格挑战，不能推出连续极限、唯一性或真实厚度。
