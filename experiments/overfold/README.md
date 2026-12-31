# 扇叶细边的受保护反折

从平片实算到 q=.24，而不是给旧静态末态补一张路径证书。先看 [窄边序列](data/v3/figures/narrow.png)、[同面积宽场对照与换连边](data/v3/figures/comparison.png)、[旋转视角](data/v3/figures/rotated.png) 和 [最急处原面放大](data/v3/figures/detail.png)，以及[真实材料坐标上的指定生长/刚度场](data/v3/figures/inputs.png)。珊瑚色是实际法向 z<0 的原三角面，没有改坐标或夸大高度。[RESULTS.md](RESULTS.md) 给出实测结论及局限，[MODEL.md](MODEL.md) 给出输入、力阈值与连续保护机制。

旋转放大：从**本仓库根目录**（含 `pyproject.toml` 与 `experiments/`）运行 `python3 -m http.server 8767 --bind 127.0.0.1 --directory .`，打开 <http://127.0.0.1:8767/experiments/overfold/viewer.html>。不要在 `experiments/overfold/` 内启动此命令。所有侧共用相机、等 xyz 尺度和全序列范围；只切换实际保存的载荷帧，不插动画帧。读取封存的已回放原始坐标副本，核对来源与数据摘要；核对失败时不画曲面。无需 npm、构建、外网资源或 scratchpad。

## 命令的共同前提

以下各段均从本仓库根目录执行，不切换工作目录；同一代码块按顺序执行；`set -eu` 使任一步失败即停止当前 shell，不能跳过失败继续封存。查看器只需上面的标准库 HTTP 服务；Python 核验、复算及出图先准备锁定环境：

```sh
set -eu
uv sync --locked --extra plot
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
```

需要仓库锁定的 Python 3.12、NumPy/SciPy；回放、复算及故障小例还需要本机 C11 编译器，出图需要 plot 依赖。运行和核验不依赖本次 ledger、主仓或任何外仓。以下计算命令在同一 shell 中沿用上面的单线程设置。临时目录均由 `mktemp -d` 独占创建；每次重跑整段会使用新目录，旧结果保留。变量只供当前代码块使用，不能只重跑其中的写入命令。

## 原档只读核验

封存的 `data/v3` 只使用以下入口：`seal`（不加 `--write`）、普通 `audit`（不加 `--replay-dir` 或 `--independent`）及 `report --verify-display`。这些命令读取现有凭据，不重新求解、不写归档文件。

```sh
set -eu
uv run --locked python -m experiments.overfold.seal experiments/overfold/data/v3
for arm in narrow spread relinked; do
  uv run --locked python -m experiments.overfold.audit "experiments/overfold/data/v3/$arm"
done
uv run --locked python -m experiments.overfold.report experiments/overfold/data/v3 --verify-display
```

本次仅勘误命令说明，v3 的40项数据与凭据未变。README 是 manifest 登记的来源，因此仅更新 `sources["README.md"]`；[历史副本](history/readme-erratum-20261229/README.md)保留原 README、原 manifest、原 SHA 与独立回读方法。不重新签发数据或回放凭据。

## 在新临时副本上重放、测量和重画

`audit --replay-dir` 会向传入的臂目录写 `replay.json`，`--independent` 会写 `audit.json`；`compare` 写 `comparison.json`，普通 `report` 写 `display.json`、PNG 和图注。即使结果字节相同也会写盘，故这些入口只能指向新副本或新算目录，不能指向封存原件。

下例复制已有完整三臂档案，重新回放和独立测量 narrow，再比较三臂、重画和核验展示。另两臂沿用副本内的原回放凭据；如需重放另两臂，重新运行整段并将两处 `narrow` 换为 `spread` 或 `relinked`。每个完整96×28序列在执行机约数分钟，完整回放再跑一次。

```sh
set -eu
overfold_check=$(mktemp -d "${TMPDIR:-/tmp}/overfold-recheck.XXXXXXXX")
cp -R experiments/overfold/data/v3 "$overfold_check/archive"
uv run --locked python -m experiments.overfold.audit "$overfold_check/archive/narrow" --replay-dir "$overfold_check/replay-narrow" --independent
uv run --locked python -m experiments.overfold.compare "$overfold_check/archive"
uv run --locked --extra plot python -m experiments.overfold.report "$overfold_check/archive"
uv run --locked python -m experiments.overfold.report "$overfold_check/archive" --verify-display
```

`$overfold_check/replay-narrow` 尚不存在，由回放程序创建其 `replay/` 与 `native/` 子目录；不能将已用过的目录再次传入。副本中的 manifest 保留作原始参照，重画后的副本不自动算作封存档案。绘图环境不同可能改变 PNG 字节，可对副本运行 `seal "$overfold_check/archive"` 检查是否仍与原清单一致；不一致应如实保留差异，不能删除清单再 `--write` 来隐藏变化。原档始终用上一节的只读命令核验。

## 从新目录完整复算

以下另建空父目录，三个 `study --out` 臂目录与各自回放目录均尚不存在。不能将 `--out` 设为 `mktemp` 已创建的父目录本身。三臂均从平片实算，之后生成故障小例、比较和报告，最后只对这份全新档案首次封存：

```sh
set -eu
overfold_new=$(mktemp -d "${TMPDIR:-/tmp}/overfold-recompute.XXXXXXXX")
for arm in narrow spread relinked; do
  uv run --locked python -m experiments.overfold.study --case "$arm" --out "$overfold_new/archive/$arm" --native-dir "$overfold_new/native-$arm"
  uv run --locked python -m experiments.overfold.audit "$overfold_new/archive/$arm" --replay-dir "$overfold_new/replay-$arm" --independent
done
uv run --locked python -m experiments.overfold.probes --out "$overfold_new/archive/probes" --native-dir "$overfold_new/native-probes"
uv run --locked python -m experiments.overfold.compare "$overfold_new/archive"
uv run --locked --extra plot python -m experiments.overfold.report "$overfold_new/archive"
uv run --locked python -m experiments.overfold.seal "$overfold_new/archive" --write
uv run --locked python -m experiments.overfold.seal "$overfold_new/archive"
```

只需代表序列时，运行一对 `study --case narrow` 和 `audit --replay-dir ... --independent` 即可；三臂比较和完整报告须等三臂齐备。省略 `--case` 也是 narrow；`--spec <json>` 可明确提供全部运行字段，归档 config.json 中 `run` 即对应格式。`--case coarse` 是64×20探索入口，不是交付的精化证据。若代码/编译器导致分叉，应新建输出并如实比较，不能重封旧档案来隐藏变化。

## 测试和浏览器检查

测试临时文件由 pytest 管理。浏览器检查需要 Node 22+ 和本机 Chrome / Chromium（可加 `--browser <可执行文件>`）；脚本自行从仓库根提供本地 HTTP 服务，不依赖上面8767端口的服务，其报告和浏览器 profile 也放入每次新建的目录：

```sh
set -eu
uv run --locked pytest -q experiments/overfold
overfold_browser=$(mktemp -d "${TMPDIR:-/tmp}/overfold-browser.XXXXXXXX")
node experiments/overfold/check-browser.mjs --out "$overfold_browser/report" --scratch "$overfold_browser/scratch"
```

## 可回读证据

每条臂包括 `config.json`（材料/固定/场/扰动/载荷/求解器/路径版本/编译与来源）、`history.npz`（X/F、逐帧 λ、initial/P/完整梯度、全部接受能量/力迹、平面与特征对）、`history.json`（面积/力/退出/帧与接受状态编号）、`trials.jsonl`（**每次实际候选目标求值**、当前锚点/候选的 float64 摘要、连续路径证书、拒绝/接受/停机事件）及 `binding.json`（文件与整条事件链绑定）。扰动基准 E0 只重复读取刚完成受保护平面预检的同一接受坐标能量，不提出新的坐标运动。候选和线搜索均进入 Motion。

不提交数千次试探的巨量中间坐标；`audit --replay-dir` 从平片确定性重建它们，逐事件、逐数组对账后才产生绑定当前文件和来源的 `replay.json`。`audit.json` 包含独立诊断，不能替代回放凭据。

所有出图/导出公开入口先核验来源、物理力、接受链、连续证书和回放凭据。坏凭据、缺事件、无力收敛帧不会绘制。`report --verify-display` 重算展示的**全部字段**，含易混的间隙/材料远近，`seal` 再绑定全部文件和本目录来源；Python `-O` 不关闭显式核验。

这些序列只证明本离散模型的算法路径与一阶平衡。没有接触厚度、接触动力学、真实实物材料校准、连续体网格收敛或非平面稳定性结论。

单独重建故障小例（仍从仓库根执行，输出子目录尚不存在）：

```sh
set -eu
overfold_probes=$(mktemp -d "${TMPDIR:-/tmp}/overfold-probes.XXXXXXXX")
uv run --locked python -m experiments.overfold.probes --out "$overfold_probes/results" --native-dir "$overfold_probes/native"
```

Round 01修订生成 v2，使用 `overfold-safety-display/1` 的不可放宽展示上限与严格配置核对。v1原始档案保留不改，仅能用提交7c39259的旧版本核验；其凭据不升级为现行代码证据。回放先捕获原始文件字节与来源，签发只绑定已验证快照，并拒绝期间文件变更或事件数矛盾。

Round 02修订：现行交付为 v3，三臂再次从平片实算并全量回放；v1/v2 原始档案均保留不改（v2 对应提交 a0c05a2）。首次封存先固定清单，展示复核返回实际核验的 display 字节、原始文件、回放凭据和来源摘要；签发前逐项比对起始清单并要求结束清单未变。报告导出及全部图注直接使用审计返回的摘要，核验后文件变化即拒绝输出。保护器独立复制输入拓扑并设只读，外部修改不会使共边定向证明失效。
