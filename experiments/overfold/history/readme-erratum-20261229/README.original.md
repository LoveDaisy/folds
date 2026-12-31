# 扇叶细边的受保护反折

从平片实算到 q=.24，而不是给旧静态末态补一张路径证书。先看 [窄边序列](data/v3/figures/narrow.png)、[同面积宽场对照与换连边](data/v3/figures/comparison.png)、[旋转视角](data/v3/figures/rotated.png) 和 [最急处原面放大](data/v3/figures/detail.png)，以及[真实材料坐标上的指定生长/刚度场](data/v3/figures/inputs.png)。珊瑚色是实际法向 z<0 的原三角面，没有改坐标或夸大高度。[RESULTS.md](RESULTS.md) 给出实测结论及局限，[MODEL.md](MODEL.md) 给出输入、力阈值与连续保护机制。

旋转放大：在仓库根运行 `python3 -m http.server 8767 --bind 127.0.0.1`，打开 <http://127.0.0.1:8767/experiments/overfold/viewer.html>。所有侧共用相机、等 xyz 尺度和全序列范围；只切换实际保存的载荷帧，不插动画帧。读取封存的已回放原始坐标副本，核对来源与数据摘要；核对失败时不画曲面。无需 npm、构建、外网资源或 scratchpad。

## 从新目录复算

需要仓库锁定的 Python 3.12、NumPy/SciPy 和本机 C11 编译器。运行和核验不依赖本次 ledger、主仓或任何外仓。BLAS/OMP 始终限制为1线程；每个完整96×28序列在执行机约数分钟，完整回放再跑一次。目录已存在会拒绝覆盖。

```sh
uv sync --locked --extra plot
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.overfold.study --case narrow --out /tmp/overfold-recompute/narrow --native-dir /tmp/overfold-native
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.overfold.audit /tmp/overfold-recompute/narrow --replay-dir /tmp/overfold-replay-narrow --independent
```

上面两条构成代表序列的完整重算和逐试探对读。改 `--case spread`、`--case relinked` 与各自新输出/回放目录即可重算两臂。省略 `--case` 也是 narrow；`--spec <json>` 可明确提供全部运行字段，归档 config.json 中 `run` 即对应格式。`--case coarse` 是64×20探索入口，不是交付的精化证据。

归档独立核验、再回放和出图（回放目录每次须全新）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.overfold.audit experiments/overfold/data/v3/narrow --replay-dir /tmp/overfold-archive-replay --independent
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.overfold.compare experiments/overfold/data/v3
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked --extra plot python -m experiments.overfold.report experiments/overfold/data/v3
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.overfold.report experiments/overfold/data/v3 --verify-display
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.overfold.seal experiments/overfold/data/v3
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked pytest -q experiments/overfold
node experiments/overfold/check-browser.mjs --out /tmp/overfold-browser --scratch /tmp/overfold-chrome
```

交付封存不覆写。重画报告和同环境同输入回放结果为确定值；若代码/编译器导致分叉，应新建输出并如实比较，不能重封旧档案来隐藏变化。对新的完整三臂档案，先全部 `audit --replay-dir ... --independent`，再 `compare`、`report`，最后 `seal <新目录> --write` 首次封存。

## 可回读证据

每条臂包括 `config.json`（材料/固定/场/扰动/载荷/求解器/路径版本/编译与来源）、`history.npz`（X/F、逐帧 λ、initial/P/完整梯度、全部接受能量/力迹、平面与特征对）、`history.json`（面积/力/退出/帧与接受状态编号）、`trials.jsonl`（**每次实际候选目标求值**、当前锚点/候选的 float64 摘要、连续路径证书、拒绝/接受/停机事件）及 `binding.json`（文件与整条事件链绑定）。扰动基准 E0 只重复读取刚完成受保护平面预检的同一接受坐标能量，不提出新的坐标运动。候选和线搜索均进入 Motion。

不提交数千次试探的巨量中间坐标；`audit --replay-dir` 从平片确定性重建它们，逐事件、逐数组对账后才产生绑定当前文件和来源的 `replay.json`。`audit.json` 包含独立诊断，不能替代回放凭据。

所有出图/导出公开入口先核验来源、物理力、接受链、连续证书和回放凭据。坏凭据、缺事件、无力收敛帧不会绘制。`report --verify-display` 重算展示的**全部字段**，含易混的间隙/材料远近，`seal` 再绑定全部文件和本目录来源；Python `-O` 不关闭显式核验。

这些序列只证明本离散模型的算法路径与一阶平衡。没有接触厚度、接触动力学、真实实物材料校准、连续体网格收敛或非平面稳定性结论。

重建故障小例（新输出目录）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.overfold.probes --out /tmp/overfold-probes --native-dir /tmp/overfold-native-probes
```

Round 01修订生成 v2，使用 `overfold-safety-display/1` 的不可放宽展示上限与严格配置核对。v1原始档案保留不改，仅能用提交7c39259的旧版本核验；其凭据不升级为现行代码证据。回放先捕获原始文件字节与来源，签发只绑定已验证快照，并拒绝期间文件变更或事件数矛盾。

Round 02修订：现行交付为 v3，三臂再次从平片实算并全量回放；v1/v2 原始档案均保留不改（v2 对应提交 a0c05a2）。首次封存先固定清单，展示复核返回实际核验的 display 字节、原始文件、回放凭据和来源摘要；签发前逐项比对起始清单并要求结束清单未变。报告导出及全部图注直接使用审计返回的摘要，核验后文件变化即拒绝输出。保护器独立复制输入拓扑并设只读，外部修改不会使共边定向证明失效。
