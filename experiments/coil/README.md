# 自由薄片的反折：横向自由度没有消除相遇

这次让三角薄片的顶点自由改变 XYZ，用材料方向下的**局部自然曲率偏好**从平片卷回。没有空间波形、目标坐标、预制螺旋或截面共同随动。复用了原伸长能、既有路径保护和排斥接口，新增本构项明确为 [`coil-hinge/1`](MODEL.md)，没有改变旧 β。

实测得到自由片中远处材料相遇并激活排斥的路径，也看到偏转输入使相遇推迟。继续加载后，两个偏转方向都再次激活接触，**本轮没有得到持续无接触的自由错开实例**。改变连边会显著改变侧移和卷曲细节，因此这里交付的是可复算的离散实验，不能当作连续薄壳的网格无关预测。

![平片到反折，同相机、等 xyz 比例，全部是真实收敛帧](data/v1/figures/skew-sequence.png)

![深卷曲局部；原连边与反向连边，同载荷、同相机、同尺度。红色为实际响应激活面](data/v1/figures/skew-detail-k13.png)

## 看旋转序列

在仓库根运行：

```sh
python3 -m http.server 8767 --bind 127.0.0.1
```

打开 <http://127.0.0.1:8767/experiments/coil/viewer.html>。拖动旋转、滚轮缩放；换对照保持相机与等比例。滑杆只选择实际加载帧，不插值；失败帧只显示停机信息，不上传几何。原始 NPZ 另保存**所有**接受状态与试探坐标，网页并未把加载帧冒充完整优化路径。没有网络库、构建工具或外部数据依赖。WebGL 浮点上传只作通常的 float32 转换，未平滑、位移或夸张坐标。

## 输入、自由度与观测

长度单位为初始长1，宽 .16；16×2格、51顶点、64三角面、144个自由 XYZ 标量。三个非共线材料点 `[0,3,4]` 固定在平片坐标，其余点自由；该小夹持区也限制应变，不是无边界孤立片。D=.0002，面内自然长度均为1。自然曲率方向 α 在材料平面中定义，κ 是加载参数而非时间。曲率偏好不是从真实双层差异生长标定来的物理定律。

κ=9 的共同输入幅值下：沿长轴 `aligned` 已激活4对排斥，α=+.45 的 `tilted` 尚未激活（远处最小间隙 .13055），α=−.35 的 `skew` 尚未激活（.036497）。α 同时改变纵向弯曲与扭转相关偏好，不能只凭这一差值宣称“横向逃逸”。实质不同的正、负偏转均继续算到 κ=13：前者 κ=11 首次加载帧激活，后者 κ=10 激活，反证了“在 κ=9 没有接触便会一直错开”。初始平片均无响应。

![同载荷的方向干预](data/v1/figures/directions-k9.png)

| 实算路径 | 末载荷 / 自由梯度∞ | 实际最小间隙 / 激活对 | 解释 |
|---|---|---|---|
| `aligned` | 9 / 1.74e−7 | .01798877 / 4 | 沿长轴偏好也自发侧移，远处材料仍相遇 |
| `guard_only` | 9 / 1.81e−4 | .002000000127 / 无响应 | κ=8 收敛；κ=9 路径回溯停机，非平衡，几何不展示 |
| `backward` | 9 / 1.52e−7 | .01798866 / 4 | 同夹持与输入，只换对角连边，接触保留，侧移显著改变 |
| `half_step` | 9 / 1.79e−7 | .01798876 / 4 | 载荷步长1→.5，原顶点末态 RMS 差1.89e−6 |
| `tilted` | 9 / 1.91e−7 | .04877699 / 0 | 全局最近对仍是近处材料；远处间隙 .13055 |
| `tilted_deep` | 13 / 1.03e−7 | .01799319 / 5 | 正偏转只是延后相遇，并非持续绕开 |
| `skew` | 13 / 8.72e−8 | .01795996 / 12 | 代表深卷曲路径；κ=12有14对，κ=13活动集合改变 |
| `skew_guard_only` | 11 / 7.75e−5 | .002000000104 / 无响应 | κ=10 收敛；κ=11停机，无后续帧 |
| `skew_backward` | 13 / 6.87e−8 | .01797538 / 3 | 最强案例的实际连边挑战；形态及激活数敏感 |

“远处”在审计中另定义为两面材料顶点间最小距离>.30；求解器**没有**用这个筛选，所有无共有顶点面对都参与响应。`skew` 末态12个活动对的材料顶点最小距离为 .35108–.52498，包含真实远处材料，而非把局部网格间隔误认成反折接触。各对的面ID、重心权重、材料点、XYZ、实际距离在各组 `audit.json/frames/geometry` 中。

## 响应究竟做了什么

![响应开关的共同载荷比较；失败帧只报停机，不绘制形态](data/v1/figures/skew-switch-k11.png)

关闭响应仍保留完全相同的路径保护，从同一平片、同一加载序列算起。`skew_guard_only` 在 κ=10 可收敛，实际间隙 .0168523；到 κ=11，在 .002 附近196次路径拒绝后停机。开启响应可继续到κ=13，末态间隙 .01795996。`aligned` 的对应关闭路径在κ=9以同样机制停机。停机只能证明这次求解器在该路径上未能继续，不证明不存在其他合法平衡。

在**同一** `skew` κ=13 坐标上实际切换能量开关：沿归一化自由弹性下降方向，响应关闭导数 −.00101531，开启总导数 +5.54e−8。对同一 `1e−6` 微步，路径认证通过；关闭时弹性能下降1.015e−9，开启时总能量增加1.50e−11。说明响应抵住了这一继续闭合的下降方向。完整向量和该步证书在 `skew/audit.json/intervention`；这是固定载荷的虚拟能量干预，不是另一个求解平衡或物理时间步。失败对照的 intervention 如未获认证，只能读作未执行的诊断，不构成放行。

![实际间隙、接触力与自由梯度；停机只作为数值点](data/v1/figures/diagnostics.png)

保护间隙 .002 是**无共有点面对**的数值硬保护；.018 是软排斥激活距离；实际距离是另行测量。共有点/共边材料只有零厚度局部分离证明。没有有限厚度壳、摩擦、接触压强或物理厚度标定。全部非平面帧稳定性为 `not_assessed`；自由梯度容差2e−7只表示一阶驻点，未算 Hessian，不能称稳定极小。

## 连边与路径的实际挑战

![共同κ=9的原连边、反向连边及减半加载步长](data/v1/figures/sensitivity.png)

三组都从平片重新求解，没有复用末态重启。`aligned` 与 `backward` 末态原顶点 RMS 差 .2472，`skew` 与 `skew_backward` 在κ=13差 .2500，远大于加载减半的1.89e−6。它们在相同夹持下的实际横向偏移和接触集合都可直接旋转查看。这支持“响应能在这些自由离散路径中激活”，不支持“该细节对网格方向鲁棒”。没有网格加密收敛或连续本构极限声明。网格各向异性以及三个固定点对分支的影响需要后续研究。

## 复算与只读核验

只读核验交付数据，不需要父仓、scratchpad、笔记或网络数据：

```sh
uv sync --locked
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked pytest -q tests experiments/coil
for case in aligned guard_only backward half_step tilted tilted_deep skew skew_guard_only skew_backward; do
  OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.coil.audit experiments/coil/data/v1/$case
 done
uv run --locked python -m experiments.coil.seal experiments/coil/data/v1
```

代表案例从平片完整重算，拒绝覆盖已有输出：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.coil.recompute experiments/coil/data/v1/skew --out outputs/coil-recompute
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.coil.audit outputs/coil-recompute --write
```

本机代表重算的 X/F、1298个状态、2228个试探和完整判定逐项一致（最大数组误差0），见 [`recompute.json`](data/v1/recompute.json)。其他机器上的优化分支可能受舍入影响；相同环境的逐路径比较若不一致会明确失败，不能据此跳过新路径的独立审计。

全部案例重新生成：

```sh
uv sync --locked --extra plot
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.coil.suite --out outputs/coil-replay
for case in aligned guard_only backward half_step tilted tilted_deep skew skew_guard_only skew_backward; do
  OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.coil.audit outputs/coil-replay/$case --write
 done
uv run --locked python -m experiments.coil.study outputs/coil-replay
uv run --locked python -m experiments.coil.seal outputs/coil-replay --write
```

`suite --case skew --out outputs/one-case` 可只生成命名输入；任一帧的完整身份为 `case + config.json + history.json/frames[i].state`，对应 `history.npz/states[state]`。`figures/provenance.json` 给出每张图的帧与相机，`display.json` 给出网页的实际加载帧。格式详见 [FORMAT.md](FORMAT.md)。所有新生成输出保留各自源哈希，源码改变应生成新目录。

浏览器核验（Node22+、本机 Chrome；无 npm 依赖）：

```sh
node experiments/coil/check-browser.mjs --out outputs/coil-browser
```

其报告检验每组每帧的**实际 WebGL 上传坐标**、真实拖动、切换同相机、失败帧不上传几何、桌面及手机默认相机完整容纳全部收敛帧、手机布局、无外部请求。交付报告在 [`browser.json`](data/v1/browser.json)。

## 证据与成本边界

审计逐条重放全部试探的源状态、整段路径证书、能量、方向导数、Armijo决定和接受链，初态必须为原始平片；unknown/invalid不能放行。无未认证重启、未来帧或跨载荷跳步。路径保护沿用 [contact 的区间证明](../contact/MODEL.md)。独立链路对每个加载帧运行既有独立静态几何检查，并用另一实现的重心约束 SLSQP 凸二次规划搜索**全部候选对的全局/远处最小距离**，只以AABB下界剪枝；不是仅复核生产者给的一对。方向差分再检验包含新铰链与响应的总力。静态复核不替代连续路径证书，QP测量也不是严格下界。

本机 Python3.12.11、锁定依赖、单线程 BLAS；每组实算约21–52秒，全部试探审计约25–52秒，硬件与并行负载影响耗时。每组 `history.json/seconds` 和 `audit.json/audit_seconds` 保留实测值。代表 `skew` 的全路径保守间隙下界 .00200144，末态实测 .01795996，两者无需相等。九组约43MB，主要是每个试探及其证书；不依赖台账即可回读。没有能量全局最优、稳定性、接触动力学或真实材料预测结论。
