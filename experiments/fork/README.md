# 同一圈宽波，两条等面积生长路径

这是 `ruffle` 的同源分叉实验。全部新文件在本目录，复用仓内版本化的 `quadratic-patch-natural-v2` 能量与 `coordinate-block-gn-lbfgs-v3` 求解器；不改原实验、共享实现或首页。本次完整核验见 [VERIFICATION.md](VERIFICATION.md)。结论与逐帧读数见 [RESULTS.md](RESULTS.md)，较密采样的完整反例见 [COUNTEREXAMPLE.md](COUNTEREXAMPLE.md)。

本地交互：在仓库根运行 `python3 -m http.server 8767 --bind 127.0.0.1`，打开 <http://127.0.0.1:8767/experiments/fork/viewer.html>。并排看或单片切换两条路径，可分别选择两种独立采样，滑杆只停在各自真实保存载荷，拖动同步相机。界面直接消费 `data/v1/geometry.bin` 的 float64 原坐标，所有 xyz 同比例；未通过展示筛选的帧不画曲面。无网络资源、插值、预刻波纹、渲染置换或高度放大。

## 模型与分叉

外半径为长度单位 1，内半径 .4；192 个等材料角 × 40 个径向区间，alternating 连边，径向 grading=1.5。内圈所有点的 xyz 固定，其他点自由；没有额外固定斜率。三角面材料重心的 `rho=(r-.4)/.6`，各面各向同性线生长

`lambda = exp(g_broad * rho^3 + g_edge * rho^32)`。

每次独立解标量系数，使 `sum(A*lambda²) = (1+q)*sum(A)`。q 是**目标面积增量**，不是实际松弛面积。主例共同前史为 q=0,.04,.06，纯 rho³；到 .06 后从同一个已接受坐标分叉。edge 固定当时 g_broad，仅增加 rho³²；broad 继续增加 rho³，始终 g_edge=0。两侧均以 .02 步长到 .12，.08/.10/.12 有严格等面积配对。共同历史的坐标、初始、λ、梯度、迹和记录逐位相同；分叉后每一步 initial 等于本侧上一真实帧，绝不再次播种。

弯曲系数是 v2 模型的 κ：内部 3e-5，外侧材料宽度 .2 内平滑降至 .02 倍。它不替换原型的无几何权重 β 定义。能量、力及曲率使用仓内模型的无量纲单位。初次起伏只来自已松弛平面的最低负谱簇随机方向（seed=7）及真实能量下降回溯；实际扰动数组与接受 RMS 存档，不以 seed 代替匹配证据。

`retain_history=True` 指同一载荷求解中跨每百次 metric 更新保留 L-BFGS 对；每个载荷仍重新调用 relax，两侧规则一致，不存在跨载荷共享优化器内存。C11 后端与 NumPy 参考能量相同；编译器、flags、源哈希记录在配置。跨后端/平台的舍入差异可能在非凸问题中改变选路，不承诺逐字节复现形态。

## 全新目录复算

以下命令从仓库根执行。输出根必须不存在，拒绝混入旧历史。无需 scratchpad、父仓或绝对源码路径。示例目录名需自行换成未存在的路径。默认 Python 3.12.11；C 后端需要本机 C11 编译器。无付费或下载模型。

```sh
uv sync --locked --extra plot
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.fork.replay --spec experiments/fork/data/v1/spec.json --out /tmp/fork-new --native-dir /tmp/fork-native
uv run --locked python -m experiments.fork.report /tmp/fork-new
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.fork.audit /tmp/fork-new --out /tmp/fork-new/verification.json
uv run --locked --extra plot python -m experiments.fork.figures /tmp/fork-new
```

replay 按显式 spec 从头算共同前史一次、续算两条分支，保留每个保存状态及力失败帧；共同前史失败则写 `failure.json`，不冒充完成分叉。分支失败停在失败帧，不补帧、不插值。若共同前史未完成，原始帧、failure.json 与外层生产记录留痕，完整分叉审计拒绝签发通过；两臂存在时 report 保留配对交集，audit 检查停机条件。未通过力/几何筛选的帧不是展示候选。去掉 `--native-dir` 可用 NumPy 参考后端，较慢且非凸选路可能不同。主例 `data/v1` 和较密采样反例 `data/dense-step` 各自为恢复并重新独立核验的原始完整运行，不以失败重启拼接。反例共同前史 q=0,.01,.02,.03,.04,.05,.06、分叉后 .01 步长到 .12，其末段发生投影反折而不作为展示候选。复算反例须显式换成 `--spec experiments/fork/data/dense-step/spec.json`，不要只换目录名。查看器可选择两种独立历史；它们不是彼此的中间帧。

平面诊断完全独立于生产历史，使用**同一个材料输入**的纯 rho³ 平面分支；每个探针从平片松弛，仅作诊断。不会插入滑杆，也不改变扰动：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.fork.production planar --out /tmp/fork-planar-new --native-dir /tmp/fork-native
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.fork.audit_planar /tmp/fork-planar-new --out /tmp/fork-planar-new/verification.json
```

诊断利用 alternating 网格每两个顶点的旋转对称性，平均去除平面求解中的舍入漂移后重新检查**完整物理力**。保留投影前后坐标及变动量，未把投影状态称为原始求解帧。Hessian 取全部 96 个角向块、每块 80 个自由度；群平均与原 H 的无穷范数误差界通过 Weyl 不等式包住原 H 的最低值。独立审核走显式稀疏 Fourier 基、置换群平均及 evx 求解，与生产的 COO 分桶/FFT/evr 不同；另用逐点稠密多项式拟合的独立标量能量测量 ± 高度方向的实际能量差。完整谱仅针对离散平面高度自由度；不代表全空间或非平面稳定性，也不把有限区间虚报为精确临界时刻。

## 回读、独立核验与图版

```sh
uv run --locked python - <<'PY'
from folds.history import load
arrays, metadata = load('experiments/fork/data/v1/runs/edge')
i, point = 4, 4700
print(metadata['config'])
print(arrays['X'][point], arrays['P'][i, point], arrays['initial'][i, point])
print(arrays['face_lambda'][i], arrays['fixed'], arrays['fixed_positions'])
print(metadata['frames'][i]['solver'], metadata['frames'][i]['geometry'])
print(arrays['gradient'][i], arrays[f'iteration_trace_{i}'])
PY
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.fork.audit experiments/fork/data/v1 --out /tmp/fork-audit.json
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.fork.audit_planar experiments/fork/data/planar-v1 --out /tmp/fork-planar-audit.json
uv run --locked python -m experiments.fork.seal
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked pytest -q experiments/fork
node experiments/fork/check-browser.mjs --out /tmp/fork-browser-new
node experiments/fork/check-browser.mjs --study dense-step --out /tmp/fork-dense-browser-new
```

浏览器检查需要 Node 22+ 和已安装 Chromium/Chrome，可 `--browser <可执行文件>`；只启动并清理自己的本地临时服务器和浏览器。逐帧截获 Canvas 实际描线，将两条材料圈与 float64 原始二进制独立投影对账，核对两侧相机与等 xyz 尺度、单片切换、桌面/手机布局及无外网请求，落盘截图与报告。三维静态图由 `figures` 使用原三角面生成，同相机和等 xyz 比例；provenance 把每个面板绑定到分支、帧与原 NPZ。`sections.png` 使用原材料点高度，`spectra.png` 展示对应频谱，不把谱峰当作褶数。仓内中文结果表可由 `uv run --locked python -m experiments.fork.results experiments/fork/data/v1 --out experiments/fork/RESULTS.md` 从原报告再生成。

`audit` 独立解目标面积方程，核对材料网格、固定、共同前史逐位身份、分叉起点、逐步 initial、实际 λ、两侧绝对目标面积、退出/迹、完整物理梯度与能量、独立标量能量、静态证书、导出原坐标及展示资格。内/外材料圈另走直接 DFT 和显著性显式左右搜索，区分频带 RMS、主谱 k 和局部峰。`--quick` 仅供开发，省略独立标量能量和初始完整最低谱重算，不能替代交付深审计。测试实际跑小网格并故意改错初始、梯度、目标面积和展示资格，即使重建导出哈希也须拒绝。所有审核检查不依赖可被 `python -O` 去掉的 assert。

新复算的私有源码快照、新解释器、实际后端观察与受信边界见 [SOURCE-BOUNDARY.md](SOURCE-BOUNDARY.md)。平面入口可显式传 `--spec`（Python API 为 `diagnose(..., spec=...)`）；默认规格在新解释器求值。

新复算必须走 `replay` 或 `production` 外层入口。冻结的 `run.py` / `planar.py` 是历史数值生产版本，保留原字节以核对原始来源；直接调用它们所得目录没有 `production.json`，不能通过交付审计。外层入口在求解返回后、report 之前以独占创建方式记录原始 spec、三臂 JSON/NPZ/预检/弯曲场和来源快照摘要。异常同样保留可得原件及异常结局，不签发通过。report、audit、seal 均不创建或刷新生产绑定；新目录不依赖本目录 manifest。

历史 `v1` / `dense-step` / `planar-v1` 恢复自 fe6201c 候选的原始文件，按 [historical-identities.json](historical-identities.json) 的固定已知身份逐文件验证；这是本次恢复时建立的历史基线，不能追称为当年生产时的独立见证。它们的 `sources.json` 保持历史快照，不要求其中旧分析代码等于当前代码。实际物理源码仍由各轨迹 `config.code_sha256` 逐个与仓内版本核对。没有运行时 git 对象依赖。

`seal` 是整目录和依赖字节清单，写入前要求两套历史的完整深审计、独立平面凭据、生产绑定及当前核验代码全部相符，并在收集最终快照时再次比对审计输入。它不替代物理回算。完整性边界是检测原件意外变动及 report 重建后的改错；不声称抵御同时恶意重写数据、固定身份表、代码及全部凭据。

## 两道核验与证据可推导范围

第一道核验先对原始生产绑定逐文件验明身份，独立于 report 的新哈希。第二道核验从材料网格和锁定实现推导语义，包含所有七个 loading 字段、顶层与 validity 的未评估稳定性、force_converged 与 equilibrium_claim、全谱预检/实际扰动、共同历史逐位身份、每一步 initial、后端、能量梯度、退出及接受迹。力通过仅为一阶，不称非平面稳定。

退出合同覆盖普通保存、预检、诊断平面与分支：接受迹中末行之前的力必须严格大于 gtol；下一次循环入口先检查 gtol，再检查 maxfun。最后一步刚耗尽 maxiter 没有下一次循环，故允许末行达到 gtol 而报告 iteration limit。接受总能量严格下降，力本身不要求单调。零步成功要求一次初始求值和空迹。metric 更新的迭代位置和坐标维数也核对。

锁定 SciPy 1.17 的 Wolfe 耗尽循环最多 17 次 phi，且不能再进入 zoom；进入 zoom 的分支至多 16 次外层 phi 加 11 次 zoom phi。互斥路径取 max(17,16+11)=27。derphi 紧随同点 phi，最终 Wolfe 复核和接受迹也命中单点缓存，不新增求值；抛错的 phi 不会继续 derphi。因此每次 Wolfe 部分至多 27 次实际计数，只有返回 fallback=True 的搜索才另获至多 30 次 Armijo 额度。设接受步 n、实际回退 f，正常退出上界为 `1+27n+30f`。line search unresolved 若 f=0，尾搜索只能在非法方向处零求值退出；若 f>0，保守允许其中一次回退属于尾搜索，另加 27。DegenerateFace 逃逸于 _step 之外，不获额外搜索额度。每次进入搜索前计数必须低于 maxfun，末次搜索仅获其分支的 27 或 57 次额度；零求值失败尾部及 metric 退化则不能产生预算超额。初始求值和零步退出单独保留。另由每个接受状态至少需要一次新求值，n 次接受要求 n<maxfun，失败/退化尾部的循环入口要求 n+1<maxfun；预算检查不能被末次搜索额度绕过。**准确的求值、回退、metric 非零元计数只能由原始绑定保证来源**；现有三列迹不能恢复未保存的线搜索坐标、证明每次 Wolfe/Armijo 判定，或独立算出精确次数。深审计只证明这些计数满足实现的必要边界，不能把“在界内”写成“准确重放”。

公开快照排除开发评审与机器日志；保留 `evidence/review02-counter.json` 的计数反例和数值网格差异诊断。原始生产、物理回算和篡改拒绝测试仍保留。`test_integrity.py` 用真实 12×3 重算逐次单改字段，重建 report 后先确认生产绑定拒绝，再**仅在测试中隔离第一道闸**，确认第二道语义闸单独拒绝。原评审中区间、能量符号、加载、后端、退出和迹等反例保留回归能力。

快速复算与命令行回读（小网格用于核验合同，不替代 192×40 形态证据）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.fork.replay --spec experiments/fork/data/small-v2/spec.json --out /tmp/fork-small-new
uv run --locked python -m experiments.fork.report /tmp/fork-small-new
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.fork.audit /tmp/fork-small-new --out /tmp/fork-small-new/verification.json
uv run --locked python -m experiments.fork.inspect /tmp/fork-small-new --arm edge --frame 4 --point 20
```

回读输出实际配置、材料点及角、全部固定点、所选点初始/保存坐标与梯度、全部逐面 λ、逐次接受迹、退出/几何/扰动记录及原始摘要。其他点和完整数组也可按上面的 `folds.history.load` 命令直接读取。新平面入口为 `python -m experiments.fork.production planar`；生产数值仍调用原有版本，没有复制能量。

## 档案布局与边界

- `data/v1/runs/{common,edge,broad}/history.npz`：X/F、材料角、固定及实际位置、所有真实 P/initial/逐面 λ/完整物理梯度、逐次迭代能量与力；JSON：完整配置、实际扰动、退出、静态几何与来源哈希。
- `preflight.npz`：首次非零载荷的真实松弛平面、梯度、最低谱簇及迹；分支只继承共同预检。`bending.npz`：实际逐顶点 κ。
- `index.json`：材料圈原顶点 ID、全谱和五档绝对高度显著性；`geometry.bin`：little-endian float64 原保存坐标。`historical.json`：旧 refined 的独立历史描述，绝不混入新路径。
- `data/planar-v1/diagnosis.{json,npz}`：独立平面探针、投影前后状态、λ、完整力/迹、最低方向、全部角向谱和独立能量符号。verification 是不同链路的回算记录。

展示候选必须同时满足力容差 1e-7、静态零厚度无交证据、最大面倾角 ≤85°（面片离投影翻转至少保留 5° 角余量） 和相邻面角 ≤45°。最后两项只是保守浅折展示筛选，不是稳定性或接触判据。当前展示全部是无反折的投影图面，不展示深反折或接触；没有试探/路径防穿透、有限厚度间隙或接触响应证据。无交证书不外推连续生长路径。非平面稳定性均为未评估。

评审修订：平面审核从独立最低谱与余项重建区间，要求完整的三个能量步长；能量差按绝对标量能量的浮点分辨率比较并单独核验符号，再核对中心曲率。各臂完整后端须等于 common；预检与生产分别检查平面约束、求解版本、选项、计数结构和退出条件。现有档案只保存接受迭代的迹，求值计数审核是结构一致性检查，不冒充逐次线搜索试探重放。深审计凭据绑定 spec、historical、index、geometry 与三臂完整原始清单；seal 写入前重新核对这些输入及物理/历史依赖，拒绝审计后改档。固定结果报告仅在逐字节复现且指定峰数及展示资格成立时生成，其他复算须重新分析。

第二轮审计修订：生产、预检和平面诊断共用同一个退出/迹契约。未耗尽 maxiter 时，达到 gtol 必须成功退出；最后一次允许迭代刚达到 gtol 时仍须报告 iteration limit，与版本化求解器的循环顺序一致。精确退出分支采用原后端存档的力值，该值另外受独立物理回算约束。接受迹须为 iterations×3 的有限非负数据，总能量逐步严格下降；没有要求力范数逐步下降。平面 loading 的系数、目标/参考面积与载荷由独立面积方程重建，求解选项固定比对 OPTIONS，投影最大改变量从投影前后坐标回算，投影后力容差不接受配置覆盖。新增测试分别修改这些记录，保留末步耗尽迭代预算与零步成功的真实求解正例。

本 Goal 第二轮评审补充：对 production-time 平面请求逐项回读 upper / bisections，验证前两点、每次二分更新、未形成正负括号或 unresolved 时提前停止，以及最终 bracket；固定历史没有请求时仍走原固定身份路径。可达 Wolfe 路径的 17/27 次独立探针在锁定 SciPy 原实现上执行，不复制循环。
