# 边缘生长集中度 · edge v1

把原圆环的径向规则从 exp(gρ³) 放开到 **λ_f=exp(gρ_fᵖ)**。λ 是自然长度倍率，λ² 是目标面积倍率。p 越大，输入越集中在外缘；没有角向生长调制、指定波数或手工形状。共享能量仍只有 `folds.energy.Sheet`。研究范围、实际结论、反例见 [RESULTS.md](RESULTS.md)，逐帧格式见 [FORMAT.md](FORMAT.md)。

从仓库根运行，依赖仅本仓与锁定环境：

```sh
uv sync --locked --extra plot
uv run --locked pytest -q experiments/edge/
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.edge.study check experiments/edge/data/v1
node experiments/edge/check-browser.mjs experiments/edge/data/v1
python3 -m http.server 8766 --bind 127.0.0.1
```

浏览器打开 <http://127.0.0.1:8766/experiments/edge/>。它只读交付的 `index.json` 与 `geometry.bin`，不触发求解，无 npm/CDN/外部资源。两侧可独立切轨迹、选实际帧、播放；拖动共用相机。每帧显示 p、β、网格、seed、g、实际总目标面积、外缘 RMS、谱峰占比、力容差和静态几何状态；回读栏列出原始外缘顶点 ID 与 xyz。默认停在面积增加 .06 的实际帧（该载荷不存在则在初态），不会借用其他轨迹的帧。播放只切保存的载荷，不插值，加载步号没有物理时间意义。

真实 Chrome/Chromium 验证（Node 22+，自动启动只监听本机的临时服务并关闭）：

```sh
node experiments/edge/check-ui.mjs --out experiments/edge/data/recheck-browser
# 可另加 --browser /absolute/path/to/chromium
```

交付的浏览器实测报告在 [data/v1/browser/report.json](data/v1/browser/report.json)。Node 检查器另从浏览器消费的 double 坐标做直接 DFT，与 Python FFT 交叉核验。Python 审计逐字节绑定这些坐标到 NPZ 权威档案。

## 复算

一条路径（拒绝覆盖已有档案）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.edge.study run --only area-p16 --out experiments/edge/data/replay-one
```

完整构建，选用一个全新的目录：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.edge.study run --out experiments/edge/data/rebuild
uv run --locked python -m experiments.edge.study build experiments/edge/data/rebuild
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.edge.study check experiments/edge/data/rebuild
uv run --locked --extra plot python -m experiments.edge.study plot experiments/edge/data/rebuild
node experiments/edge/check-browser.mjs experiments/edge/data/rebuild
```

`--spec <json>` 可提供另一份合法配置，`--only` 必须是其中存在的 ID。`build` 要求所有配置的轨迹齐备，只读取/测量/导出，不求解。浏览器页面固定读取交付 `data/v1`；另建目录的数据可用 [browser.mjs](browser.mjs) 的 `loadEdge(baseURL)` / `frameData(map,id,index)` 直接消费。命令不依赖 scratchpad、原笔记或其他仓库。沿用本仓 `experiments/ring/analysis.py` 的谱/外缘比较/二进制工具和 `experiments/ring/browser.mjs` 的无框架读取工具，不修改它们。

## 设计和证据边界

[sampling.json](sampling.json) 冻结全部输入，副本也在数据目录。初始外半径 1，内半径 .4，内圈位置固定但法向不夹持，外缘自由。ρ 在**材料三角面质心**上计算为 clip((|mean(X_f)|−r0)/(1−r0),0,1)。有限网格及对角线不具有连续旋转对称性；径向公式保持旋转不变，未手调任何角向量。β 保持原型无几何权重定义，不能解释为物理厚度。

`area_excess` 路径控制 **q=Σ A⁰_f exp(2gρ_fᵖ)/Σ A⁰_f−1**，每个 p、网格和载荷重新解一个单调标量方程。因此等 q 比较的是同一离散总目标面积，不是相同 g，也不是实际形变后的表面积。`g` 对照直接固定指数系数，较大 p 在同 g 下通常长得更少。每帧还保存实际 λ、目标面积、最大面 λ 和外侧 1/4 材料宽度承载的新增目标面积比例。这最后一项按面质心归箱，不是解析连续面积积分。

从真实 g=0 平面开始。近乎平坦时先求当前载荷的面内平衡，重建高度 Hessian，用最低负曲率簇的种子高斯组合进行高度扰动，能量实际下降才接受。最低簇触及谱尾时自动扩展特征对数量；不截断后冒充完整。存储整个预检、系数、实际扰动和回溯。只从通过独立力容差的帧续算；几何 unknown 后的继续探索仍保存并显式排除形态认证。没有未来帧、角向噪声调制或目标波数。

三维求解使用共享 STRICT（ftol=0、gtol=2e-8、独立自由梯度∞≤1e-7）；面内预检使用 PLANAR（独立≤1e-8）。SciPy success、独立一阶力容差、静态无交和起伏幅度分开报告。非平面 Hessian 未评估，全部二阶稳定性为 `not_assessed`；小梯度不证明局部极小或全局最优。

只把力容差、有限性、固定点和静态无交证书都通过且外缘 RMS≥.001 的帧标为可用可见形态。RMS 阈值是公开观测门槛，非视觉审美判决；谱峰只是材料角高度的主频，不等于完整三维花边形态。完整功率谱和径向多个材料圈的观测均保留。unknown 是投影充分证书不可用，不是已发生自交；既没有接触响应，也没有有限厚度或加载间连续碰撞保证。

同 β 换网格改变了离散模型；敏感性数据不作连续材料收敛声明，也不跨网格按能量排名。种子、幅度、步长对照分别用于识别选路影响；同一 k 也应核对幅度、谱和外缘对齐距离，不能当作同一三维分支的证据。
