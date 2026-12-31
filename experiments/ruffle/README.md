# 宽带之后，边缘继续生长

先看 [RESULTS](RESULTS.md) 和 `data/v1/figures/` 的同视角原始三角面，再看 [MODEL](MODEL.md)。所有新实现必须显式选择，原实验与历史档案不变。

锁定环境（Python 3.12.11、NumPy 2.3.5、SciPy 1.17.0）：

```sh
uv sync --locked --extra plot
uv run --locked pytest -q tests experiments/ruffle
```

一条代表序列，写到全新目录，拒绝覆盖已有同名轨迹：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ruffle.study --spec experiments/ruffle/sampling.json --only resolved-v2 --out /tmp/ruffle-replay --native-dir /tmp/ruffle-native
```

去掉 `--only resolved-v2` 可复算全部条件；去掉 `--native-dir` 使用同能量的 NumPy 参考后端。后端的微小舍入差异可能影响非凸问题的分支，不保证跨后端坐标相同。C 后端只需本机 C11 编译器；编译器版本、`-O3 -std=c11 -shared -fPIC`、源哈希写入配置，没有 fast-math、多线程或新 Python 依赖。示范环境是 Apple clang 16、arm64，线程变量固定为 1。

完整新目录回读（包含全部 spec 轨迹时）：

```sh
uv run --locked python -m experiments.ruffle.report /tmp/ruffle-replay
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ruffle.audit /tmp/ruffle-replay
```

单轨迹可直接用 `folds.history.load('/tmp/ruffle-replay/runs/resolved-v2')` 读取。`history.npz` 是原材料 X、面 F、固定点及实际位置、材料角、全部真实 P/initial、逐面 λ、完整物理梯度和每步迭代迹；`history.json` 是输入与源哈希、退出、能量/力、实际扰动、静态几何/稳定性状态；`preflight.npz` 是首次负曲率预检的平面位置、梯度、迹与最低特征对；`bending.npz` 是实际逐顶点 κ。新模型档案使用专用审计，不能交给只认识旧 β 的通用能量核验器。

`report` 的 `index.json` 含每个材料圈原顶点 ID、实际振幅与全谱，`geometry.bin` 是 little-endian float64 原坐标（三维平片材料坐标 + 所有实际三维帧）。没有平滑、插值显示、增高或角向输入。分析频带 k1..5 与 k≥8 只用于读数；不能反推为褶数，也不能自动排除单波谐波。

本地交互回读：在仓库根运行 `python3 -m http.server 8767 --bind 127.0.0.1`，打开 `http://127.0.0.1:8767/experiments/ruffle/viewer.html`。页面无外网资源，左右共享相机和等 xyz 比例；不同步数的轨迹按实际帧序号展示，各侧标明 q，缺帧不补。严格等 q 比较以报告中的指定帧为准。

档案不依赖父仓、scratchpad 或外部笔记。修订前固定默认路径的同源复算四文件哈希完全一致，凭据见 `data/v1/reproduction.json`；几何、力与谱一致性见 `verification.json`；模型偏差实测见 `calibration.json`。这些凭据仍属于当时的源码与求解版本。

当前求解修订 `coordinate-block-gn-lbfgs-v3` 严格核对 Wolfe 成功与充分下降回退，保持 v2 能量及默认清空历史策略；修订可能改变失败搜索后的轨迹，不承诺与旧求解器逐字节复现。独立能量按秩扩圈、原生材料布局与曲率探针选择也已修正，细节见 [MODEL](MODEL.md)。旧档案来源仍由原哈希及冻结数据外 `historical-sources/` 的原字节严格核对。核验冻结档案时指定新输出，避免覆盖：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ruffle.audit experiments/ruffle/data/v1 --out /tmp/ruffle-v1-audit.json
```

图版重建与当前状态的曲率探针：

```sh
uv run --locked --extra plot python -m experiments.ruffle.figures experiments/ruffle/data/v1 --suite
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ruffle.instability experiments/ruffle/data/v1/runs/resolved-v2 --frame 5 --out /tmp/ruffle-witness --native-dir /tmp/ruffle-native
```

短迭代 LOBPCG 只找下降见证，未收敛/没找到负方向均不能证明稳定。读数见 `nonplanar-witness/`。初次平面负曲率也不是临界载荷或连续薄片失稳波数标定。

扰动匹配以实际接受的自由高度 RMS 为准，而不是相同 seed 或名义值。`matched-forward-base ↔ forward` 都实际接受 .00125；`history-retained ↔ refined/halfstep/seed19` 都接受 .0025；`matched-history-base ↔ together` 都接受 .00125。网格改变时最低负谱子空间及随机方向不同，匹配振幅不等于匹配完整物理扰动场。跨网格匹配 q，参考多边形面积略变，不声称绝对目标面积逐位相同。

独立标量能量/高曲率附近力差分与已记录浏览器像素回读：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ruffle.force_check experiments/ruffle/data/v1
uv run --locked python -m experiments.ruffle.browser_audit experiments/ruffle/data/v1
uv run --locked python -c 'from folds.history import load; a,m=load("experiments/ruffle/data/v1/runs/resolved-v2"); print(a["P"].shape); print(a["X"][4700],a["P"][-1,4700]); print(m["frames"][-1]["solver"])'
```

浏览器拟合命令重新核对已记录的像素采样与原NPZ；它不伪称重新启动浏览器。交互检查记录与桌面/手机截图在 `data/v1/browser/`。
