# 开放扇叶：大起伏上长出细边

先看 `data/v1/figures/main.png` 的真实载荷序列、`intervention.png` 的同相机匹配对照、`comparison.png` 的探针总览及 `detail.png` 的局部原面放大。交互逐帧：在仓库根运行 `python3 -m http.server 8767 --bind 127.0.0.1`，打开 <http://127.0.0.1:8767/experiments/frond/viewer.html>。没有外网资源。输入场实图见 `inputs.png`（原材料坐标上的指定 log λ 与 κ，区别于变形曲面）。最终形态与可信范围见 [RESULTS.md](RESULTS.md)。

输入是一张拓扑为圆盘、开口的偏斜扇叶，内侧短弧固定位置，长外边及两侧自由。外半径 `R(θ)=1+.35θ/2.15`，`θ∈[-2.15,2.15]`，内半径 `.12`；没有内洞、周向周期边界或角向生长波纹。固定弧长约 `.516`，固定点只约束位置，不夹持面法向。长度以半径 1 的无量纲单位计。偏斜与两处侧边角点是输入；褶皱、三维主鞍形与次级边缘起伏由求解形成，不冒称模拟了某个实物。

仅复用合入的 `folds.ruffle_patch_v2.PatchSheet`（`quadratic-patch-natural-v2`）及 `folds.ruffle_solver_v1.relax`（`coordinate-block-gn-lbfgs-v3`）。没有另写能量、改历史 β 定义或共享文件；能量公式与既有校准边界见 [版本化模型说明](../ruffle/MODEL.md)。无接触模型，选择能用严格正 XY 投影证明静态无交的浅折。非候选帧只存档和列出诊断，不绘制其曲面。没有深反折、接触、路径安全或非平面稳定性声明。

## 输入场与匹配反事实

`d(X)` 是到**全部自由边分段直线**的最短材料距离；固定基部附近用宽度 `.22` 的三次 smoothstep 消去生长。宽场 `wb=fade exp(-(d/.28)²)`，窄场 `we=fade exp(-(d/.045)²)`。逐面在材料三角形质心取样，等向自然长度 `λ=exp(gb wb+ge we)`。面积标量 q 由 `sum(A λ²)/sum(A)-1` 定义；求根确定幅值，不指派褶数或目标轮廓。

`main` 先宽带长到 `q=.06`，此后保持 gb，追加窄场；`spread` 继续同一个宽场，逐帧**同域、同连边、同固定、同 κ、同 q 与目标面积、同实际初始扰动**。这是关键反事实：生长局部化的位置是否必要，而非总面积是否变大。窄带与宽带并非同应力，也不宣称对照仅改一个数。弯曲 κ 从内部 `3e-5`，在到自由边 `.18` 的带内平滑降到 `.015` 倍；两个干预臂完全相同。

初次偏离平面：先求平面平衡，再求最低高度 Hessian 的负特征簇，由 seed=7 在簇内抽方向，经全能量下降回溯，名义自由高度 RMS `.00125`。实际接受值、系数、特征对、平面、初始与完整物理梯度均归档。后续用上一步真实三维坐标继续，不预制边缘波。跨网格、换连边时负子空间改变，RMS 相同不等于完整物理扰动相同；不是唯一分支证明。

## 从全新目录复算

Python 3.12.11，锁定依赖；建议始终限制 BLAS 线程。只需当前仓库，不依赖原始笔记、scratchpad、父仓或绝对路径。

```sh
uv sync --locked --extra plot
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.frond.study --only main --out /tmp/frond-replay --native-dir /tmp/frond-native
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.frond.audit /tmp/frond-replay --independent --out /tmp/frond-replay/independent.json
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.frond.report /tmp/frond-replay
uv run --locked --extra plot python -m experiments.frond.plot /tmp/frond-replay
```

输出目录下的同名轨迹已存在会拒绝覆盖。`--only spread` 可补匹配对照；省略 `--only` 计算 `spec.json` 中全部七条路径，含失败边界。完整七路径后，可运行 `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.frond.compare /tmp/frond-replay` 重建配对与探针报告。C 后端用本机 C11 编译器串行构建（版本、源哈希和 `-O3 -std=c11 -shared -fPIC` 记入配置，无 fast-math），不指定 `--native-dir` 则用原 NumPy 后端。非凸轨迹不承诺跨编译器或后端逐位相同。

归档检查与图重建：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.frond.audit experiments/frond/data/v1 --independent --out /tmp/frond-independent.json
uv run --locked python -m experiments.frond.seal experiments/frond/data/v1
uv run --locked pytest -q experiments/frond
node experiments/frond/check-browser.mjs --out /tmp/frond-browser --scratch /tmp/frond-chrome
```

`plot` 的命令行、直接 surfaces 和 input_fields 入口均先调用同一审计，在任何选帧/创建图形之前核验；批量出图每路径只审计一次，并直接使用审计返回的同一内存快照，不再重读候选标记。`audit` 强制模型标识与已记录的后端结构；C后端核对编译器/选项记录、源码摘要与sources一致，不要求审计机安装原编译器，也不把元数据核对称为二进制来源认证。预检分支按实际前态重建，完整特征簇须正交归一。`audit` 不覆盖输入；重算全部能量、物理梯度、载荷场、固定位置、扰动、最低谱（独立 LAPACK driver）、退出记录与投影检查。平面预检、失败平面和三维使用同一个退出/轨迹核验函数，双向核对成功标记、状态、消息、选项、重算梯度、轨迹有限性/长度/初始下降与终点；iteration_limit 允许最后接受步刚达到 gtol 的真实时序。`--independent` 另在每条路径首末帧、最后候选及 q=.09 代表帧，用已有独立逐点稠密多项式标量能量检查、三个随机方向的全能量力差分和 3D 三角形分离证书，独立于生产稀疏算子与 XY 投影。力差分在归档曲面附近另加自由向量 RMS=.0002 的确定随机位移，以避免仅在近零梯度点比较；空间证书与标量能量仍在原归档坐标检查，非候选允许 unknown。核验函数没有可被 `-O` 剥离的 assert。seal 绑定所有交付文件和本目录源码，并逐顶点核对交互坐标；篡改记录/坐标/字段可检出。新结果可在另一个全新目录 `seal --write`，不会重封既有档案。

## 可回读材料

每个运行目录有 `config.json`（输入、线程外后端/编译信息、求解选项、源码哈希）、`history.json`（实际载荷、目标面积、能量/力、退出与候选几何状态）、`history.npz`（X/F、材料角、固定点及其位置、边界、κ、逐帧 λ / initial / P / 完整梯度 / 迭代能量和力迹，以及首次平面和特征对）。NPZ 坐标保持 float64，不平滑、不插帧、不改坐标、不拉高。可直接读取：

```sh
uv run --locked python -c 'import json,numpy as np; p="experiments/frond/data/v1/main/"; a=np.load(p+"history.npz"); m=json.load(open(p+"history.json")); i=3; v=2800; print(a["X"][v],a["P"][i,v],a["initial"][i,v],a["gradient"][i,v]); print(m["frames"][i])'
```

`display.json` 是实际原始顶点与面索引的便携副本；report 必须先审计才导出。交互相机左右共享，等 xyz 比例；按相同实际 q 配对，缺帧留空。局部图只截取指定材料面，不产生新面。色彩表示实际 z，仅作着色。图旁 JSON 记录来源哈希、原帧号、镜头和范围。`resolution.json` 给出边缘带内原径向采样点与距离；`verification.json` 给出每帧实测量。高通残差与显著峰是描述性读数，不自动证明独立次级失稳，更不是输入或通过标准。

## 配对闸、提前停机与源码版本

`compare` 与 `plot` 的关系图均消费 `audit.check(return_loaded=True)` 的数组/元数据快照及同次审计绑定的配置。共享配对闸核对 main/spread 身份、解析默认值后的宽窄生长律、网格/材料/固定/κ/求解与扰动输入、实际共同初态、共同载荷之前的完整加载序列和干预前路径；每个共同载荷都从归档 λ² 积分目标面积，干预后要求两臂实际 λ 不同。配对阈值必须等于 `study.target` 定义的默认 `.06`，两臂共同推迟阈值也会拒绝（包括后续载荷已分化、但所画 .09 尚未分化的情况）。自定义阈值的合法档案仍可审计及出单臂诊断图，不属于本实验的匹配反事实。不能仅改 id 或交换目录来制造有效对照。`surfaces` 同时包含两臂时也检查实际载荷匹配；单臂诊断不要求对照臂存在。关系验证不把几何或力失败改成候选。

`comparison.json` 保留原有 matched/probes 读数，新增 `pairing`：实际场最大差、实际面积差、共同帧、缺失载荷和是否已观察到干预后共同帧。只比较真实共同载荷，不插值或假定第二帧一定存在。提前停止或没有 q=.09 候选时，逐帧图仍输出，失败曲面继续隐藏。缺失的配对/局部图会在标准输出及同名 JSON 中记录 `status=skipped` 与原因，并清除上次遗留的同名 PNG。指定输入场图只要求共同 q=.09 输入存在，不把它当作变形候选图。

原 `data/v1/manifest.json` 保持逐字节不变。`historical-sources/manifest.json` 仅允许摘要为 `004efd6db6458b5d92122617588c844d49c9591b8cf709020497f50725814d73` 的精确历史封存清单，其全部旧源码以摘要命名的 `.txt` 文件逐字节保存、只作核对，不执行。修改旧档文件或旧 manifest 均拒绝；这个例外不能用于封存新输出。历史源码不表示当前执行的实现。

当前本目录代码、测试、说明及历史快照由 `source-binding.json` 绑定；核验旧档同样先核对这份当前绑定。新目录 `seal --write` 只产生 `frond.seal/2`，绑定全部当前来源（包括该绑定文件及历史快照），旧来源不能混入新清单。核验不覆盖、不降级已有封存，也不自动更新源码绑定。修改当前源码后须有意重新生成绑定并重新运行测试；在仓库根使用：

```sh
uv run --locked python - <<'PY'
from experiments.frond import seal
from experiments.frond.study import write
sources = seal.source_map()
sources.pop(seal.BINDING.relative_to(seal.REPO).as_posix())
write(seal.BINDING, dict(schema='frond.source-binding/1', sources=sources))
PY
```

## 异机读档与严格重建

原 v1 的输入核验由 `inputs.py` 承载：先核实上述精确旧 manifest，按 **config 原始字节摘要** 匹配运行，再核实仓内参考 NPZ 的完整摘要。传入的 X/F、固定点/位置、边界、材料角、κ 和实际 λ 必须与该参考数组的形状、dtype 和字节严格相同；改目录名或使用相似配置不会取得历史许可。材料点重建仍作独立核对，但审计算子、能量/梯度、几何与测量使用核实过的原 X、κ 和实际 λ，不用异机三角函数或求根的末位差产生新物理输入。其余新配置仍要求输入精确重建；原档整体完整性继续由原 seal 的逐文件摘要检查，审计仍重算保存状态与候选判据，不能用输入身份代替实算。

只有独立浮点派生的重建量和显示测量连续量容许 `64 * float64_eps * max(1, |expected|)` 的绝对误差（κ 重建以自身幅值缩放，不设单位下限）。这是 binary64 舍入量级的小界：已知异机材料点差 `2.22e-16`、材料边长读数差 `8.88e-16`；没有使用百分比误差或扩大力阈值。显示原坐标、力、载荷、几何/资格直接复制量与峰谷索引严格相等；unknown 仍不能成为候选或出现在曲面图版中。原有物理重算容差、力阈值、离散与退出判据保留。

普通只读核验（输出务必指向新目录）：

```sh
uv run --locked python -m experiments.frond.audit experiments/frond/data/v1 --out outputs/frond-audit.json --independent
uv run --locked python -m experiments.frond.seal experiments/frond/data/v1
```

`audit --strict-rebuild` 保留本机从配置逐位重建输入（含 λ）的能力；报告 `input_verification` 区分 `byte-bound-v1`、`exact-rebuild`、`strict-rebuild`。严格重建在 libm 舍入不同的平台可以报 `input X` 失败，这仅是逐位重建不成立，不能据此改变原档资格。默认核验也不接受原始数组的一位篡改；新增测试实际改写 NPZ 与 display.json，分别验证原始输入/显示复制量/峰索引严格拒绝、连续测量在小界内接受及界外拒绝。

JSON 类型在任何 NumPy 转型前逐叶核对：索引和帧号只接受整数、资格只接受布尔值、连续数值拒绝布尔值（包括混合嵌套列表）。几何复制记录同样核对叶值类型。扰动的 `cluster_indices` 要求整数列表且与重算索引逐项精确一致，只有连续扰动量使用原浮点容差。这些检查同时覆盖直接核验和首次封存入口。

历史记录也在数值比较前按独立类型合同校验：载荷/能量/力拒绝bool，证书计数及面索引为真正整数。`close` 与派生量小界入口均在 NumPy 转型前拒绝混合列表内的布尔值；离散扰动计数精确比较。显示的 force/q/candidate 使用固定类型要求，同时检查历史记录自身的类型，禁止历史和显示同步携带坏类型而互相认证。反例覆盖 history 单改后的审计、重新导出、同步坏值直接显示核验及首次封存。
