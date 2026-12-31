# 圆环形态地图 · v1

本实验使用 `src/folds/energy.py` 的同一套薄片能量，以生长 g 和离散弯曲权重 β 为轴，保存真实求解的三维材料点。入口数据是 [data/v1/map.json](data/v1/map.json)，结论和实际统计见 [RESULTS.md](RESULTS.md)，二进制格式见 [FORMAT.md](FORMAT.md)。没有网页、接触响应、渲染厚度、平滑或高度夸张；准静态帧没有物理时间含义。

从仓库根目录执行：

```sh
uv sync --locked --extra plot
uv run --locked pytest -q experiments/ring/
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ring.study verify experiments/ring/data/v1
node experiments/ring/check-browser.mjs experiments/ring/data/v1
```

`verification.json` 是独立重算后的记录。它会核对所有历程的材料域、逐面 λ、载荷顺序、分项能量、梯度、力容差、外缘观测、几何证书；对新增路径还重建平面预检 Hzz，使用不同于生成器的 LAPACK 驱动求最低谱，复算完整能量差分及种子扰动，核对三维续算初态。最后从双精度档案重建整个地图和浏览器二进制，逐项比较。Node 另用浏览器读取器从 float32 坐标重算 RMS、DFT 和固定位置。审计通过表示记录一致，不能把原型未达力容差的帧改称平衡。

指定轨迹重建示例（80×9、β=.0002、seed 7，含 g=0 的真实平面）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ring.study run --spec experiments/ring/sampling.json --only map-b200u-s7 --out outputs/ring-single
```

结果为 `outputs/ring-single/runs/map-b200u-s7/history.{json,npz}` 及 `preflight.npz`。输入和顺序完全由 [sampling.json](sampling.json) 中该 ID 决定，配置也嵌在结果中。`b200u` 表示 β=200×10⁻⁶，名称不含物理厚度解释。单轨迹输出只含一条新路径，不能执行要求全体路径的 `build`。

整张地图重建（已有的共享 v1 原型与改良证据从仓内读取，绝不覆盖）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ring.study run --out outputs/ring-rebuild
uv run --locked python -m experiments.ring.study build outputs/ring-rebuild
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.ring.study verify outputs/ring-rebuild
uv run --locked --extra plot python -m experiments.ring.study plot outputs/ring-rebuild
node experiments/ring/check-browser.mjs outputs/ring-rebuild
```

生成器拒绝覆盖已有轨迹；重跑请用新目录。`build` 要求 spec 中所有路径齐备。它只做读取、测量和导出，不再求解。新目录中的原档案回链会按目录位置计算，可在本仓任意位置构建。交付数据没有绝对路径、pickle、scratchpad 或其他仓依赖。`uv.lock` 锁定 Python 依赖，Python 为 3.12.11。单线程 BLAS 避免不必要的算力竞争；不同平台、简并特征空间基底和浮点舍入可能改变非线性分支，不承诺跨平台逐位一致。

原型 seed 7 的六步、逐步 σ=1e-4 高度噪声、宽松停机选项保留在共享 `data/results/v1/legacy/`，本实验通过相对回链与 SHA256 引用。共享 `improved/` 是另一组六步历史参照，不能与本轮从 g=0 开始的多种子样本混算为独立重复。每格的 `members` 保留所有协议，`map_statistics` 只统计本轮同配置的 `map` 组。敏感性单独成组。

新加载从精确平面开始；近乎平坦时先松弛面内平衡，再按**当前载荷**最低负曲率簇的种子高斯组合扰动，实测降能后严格三维松弛。只在独立力容差通过后续算。没有输入目标波数、角向调制噪声或未来帧。扰动幅度、简并簇阈值和求解选项均嵌入配置；算法与共享改良加载同源。g=0 的预检数值也归档，极小舍入差可以旋转简并基底，因此本轮 seed 7 和旧六步参照的相位不应强行相等。

β 仍是无几何权重的原型参数。相同 β 的换网格实验只是**离散敏感性对照**，不是同物理厚度的收敛证明。所有非平面稳定性均为 `not_assessed`。`certified_no_intersection` 仅证明该静态零厚度表面无交；`unknown` 表示充分证书不可用，不表示已自交。未计算连续碰撞，也不声称解决了接触。
