# 连续防穿透与窄片自排斥 · contact v2

这一轮用**局部均匀自然曲率**把一张平的三角窄片实际卷回，测得远处材料靠近后激活的自排斥。输入没有空间波形、目标三维坐标、未来帧或指定褶数。接触响应与路径保护独立于弹性能，位于 [`src/folds/contact.py`](../../src/folds/contact.py)。原有 `Sheet`、无几何权重的 β、历史求解器和档案均未改变。

这里采用受约束的可展窄片基准：真实 XYZ 三角面，但运动限于柱状可展形，不是自由 xyz 的一般生长薄片。物理厚度没有标定；“接触激活”指进入声明的数值排斥距离。当前验证足以支持下一阶段接入其他弹性能做实验，不能据此断言复杂生长已解决接触。

![真实加载序列，同相机等 xyz 比例](data/v2/figures/sequence.png)

![实际接近处：开启、仅保护、无保护诊断，同相机同尺度](data/v2/figures/contact_detail.png)

v2 修复配置入口的 NumPy 标量精度/整数溢出问题：受支持实数标量统一为 binary64，两条放行分支共用 clearance+ε 的向上舍入阈值。总对照图明确标记失效与已确认相交。v1 历史档案保持不变，其源代码绑定对应提交 `c944930`；以下复算与核验指向 v2。

## 实测与对照

长度单位是初始窄片长 1；宽 .06，24 个纵向区间、50 个材料顶点、48 个三角面。自然曲率 κ 从 0 到 8，步长 .5，没有物理时间标定。排斥激活距离 .02，非邻接面硬保护间隙 .002，长度余量 1e-10。

| 对照 | 实际执行 | 末态与证据边界 |
|---|---|---|
| `on` | 路径保护 + 排斥 | 到 κ=8；482 个状态、488 次试探；17 个加载帧均达受约束梯度容差 2e-7。κ=6.5 首次加载帧激活，κ=8 有 9 对激活面。 |
| `guard_only` | 同一路径保护，排斥关闭 | κ=6.5 停机；384 个状态、646 次试探，263 次路径拒绝。末态间隙约 .00200000010024，梯度 .00241485，**未收敛**。失败末态不作为平衡形态。 |
| `off` | 保护与排斥均关闭 | 从相同平片到 κ=8，465 个状态；κ≥6.5 测得零间距并提供精确有理数穿越见证。**只作失效诊断**，不作为合法形态。 |

`on` 在 κ=8 的最小非邻接面间距 .0189603099，接触能量 2.24498e-5，接触 xyz 力范数 .03738462，受约束总梯度∞为 1.70689e-8。全执行路径上可回读的**保守**最小间隙下界 .0022208994，远小于末态实测距离也正常：固定分离轴、AABB 与整个试探区间会降低界的紧致性。只有完整通过的路径才有下界；失败试探的已认证前缀不构成执行许可。

固定同一 κ=8 接触态，把响应实际关掉：沿弹性下降方向的导数为 −.00466637，开启时总导数约 −1.46e-8。步长 1e-6 的同一几何移动通过保护，关闭时弹性能下降约 4.66635e-9，开启时总能量变化约 +2.88e-13。排斥在平衡中抵住了继续闭合的趋势。完整方向、能量和步长证书在 [`audit.json`](data/v2/audit.json) 的 `intervention`；它与整条 on/guard_only 开关对照互补。

![间隙、接触力和受约束梯度](data/v2/figures/diagnostics.png)

## 从零复算

在仓库根执行；只用本仓文件与锁定 Python 环境，不读取父仓、scratchpad、外部笔记或网络数据。输出必须是新目录，生成器拒绝覆盖已有结果。

```sh
uv sync --locked --extra plot
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.contact.run --out outputs/contact-replay
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.contact.edge --out outputs/contact-replay/edge.json
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.contact.audit outputs/contact-replay --write
uv run --locked --extra plot python -m experiments.contact.plot outputs/contact-replay
uv run --locked python -m experiments.contact.seal outputs/contact-replay --write
```

交付数据的只读核验（不触发求解，不重写档案）：

```sh
uv sync --locked
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.contact.audit experiments/contact/data/v2
uv run --locked python -m experiments.contact.seal experiments/contact/data/v2 --verifier-manifest experiments/contact/verification/v2.json
uv run --locked pytest -q tests/test_contact* experiments/contact
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked pytest -q tests experiments
```

异机核验必须显式选择 `archive` 模式；默认仍是原来的严格逐位回放。异机模式先核对整个封存的原始字节、历史来源及当前核验器绑定，再检查每次试探及接受链。接受路径用原档保存的 XYZ 重新认证，拒绝试探的 XYZ 只能从保存的角度异机重建。材料点、三角面、角度接受链、路径状态/失败原因、接受判定、激活对数、力容差判定保持精确比较。新增的独立派生数值比较使用绝对误差 `2e-14`、相对误差零（原有能量与梯度核对判据保留）；坐标采用 `2*(segments+4)*eps*length` 的经验重建界（24 段单位长约 `1.24e-14`，不是 libm 的普适保证）。原始及复算的每个路径叶片下界均须严格大于原 `gap_threshold`，不因数值接近而豁免。独立距离/方向差分误差仍分别须低于原 `2e-7`/`1e-7` 判据。

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.contact.audit experiments/contact/data/v2 --mode archive --verifier-manifest experiments/contact/verification/v2.json --report outputs/contact-archive-check.json
```

`--report` 必须是封存外的新文件，父目录须已存在；异机模式禁止 `--write`。报告逐项列出派生量最大偏差。路径状态、原因或接受判定变化会拒绝核验；细分节点、区间或失败位置变化时，仍比较所有非分区字段及共有区间的下界，并检查各自前缀、覆盖与最小值自洽；仅无法对应的区间及分区元数据标记为不可重放，同时保存原始及异机两份完整证书到 `verification.unavailable`，标记 `certificate_partition_replay=false`，**不宣称精确重放**。封存字节仍逐位核对；新报告是原档的独立复核，不能替换原审计。

原版本的独立数值凭据见 [`verification/archive-platform.json`](verification/archive-platform.json)：公开版仅保留原档全路径异机数值复核，排除机器命令、执行日志、测试转录和新运行的过程记录；这些旧凭据不代表本公开快照已执行全量验收。实测发现：v2 坐标重建最大差 `1.11e-16`，`guard_only` 的一条被拒试探改变了失败细分区间与节点数，接受判定及失败原因不变。因此 Linux 上原始严格审计应继续失败；异机复核应遍历 on/guard_only/off 的所有试探，独立核对原始接受 XYZ 的全部执行路径，并明确保留这处无法精确重放的边界。同一机器上的新记录须另按“从零复算”在新目录生成，并通过默认严格写审计、封存和只读全回放；它验证当前严格能力，不能冒充审核原档。

核验必须保留 Python 断言。`seal` 和 `audit`（包括直接调用 `audit()`、`verify()` 与 `--write`）遇到 `-O`、`-OO`、非零 `PYTHONOPTIMIZE` 或单独优化编译的核验模块，会在核验和写入前明确失败，不生成通过报告。若提示 `requires assertions`，先执行 `unset PYTHONOPTIMIZE`，移除命令中的 `-O`/`-OO`，使用仓库的 `.py` 源码重跑上面的锁定环境命令。

v2 的数据、图、配置和原 `manifest.json` 均保持交付时的字节。历史 manifest 绑定的是当时的核验器，因此当前源码下省略 `--verifier-manifest` 会正确报告来源变化；v1 也不会因为更新核验器而获得通过。独立的 [`verification/v2.json`](verification/v2.json) 固定 v2 原 manifest 的 SHA-256，并绑定当前完整来源集合（含核验回归测试）。核验器只允许 `seal.py`、`audit.py` 与新增 `tests/test_contact_verification*.py` 的来源差异；求解、几何、绘图、其他测试、环境锁等来源仍须匹配原清单，所有证据文件也须完整匹配。该清单不复制结果、不重签历史档案，且只能用于只读核验。它同原 manifest 一样是版本控制中的来源记录，不是外部信任签名；复核物理/数值结果还须运行 `audit`。新复算目录仍用普通 `seal --write` 绑定当次来源，无需这个 v2 清单。

本机 Python 3.12.11、单线程 BLAS：首次实跑 on 约 3.6 秒、仅保护约 22 秒、off 约 .6 秒；逐试探重放与所有保护状态独立静态检查约 43 秒，edge 三帧距离与静态审计约 13 秒（并行验证时）。实际耗时保存在每组 `history.json`、`audit.json` 与 `edge.json`，硬件及系统负载会改变耗时。默认三个对照数据约 2 MB，图另计。没有网格收敛、物理参数反演或长时间动力学声明。

## 局部驱动、自由度与能量

材料坐标 `X=(s,y)` 固定，`s∈[0,1]`，两条横向轨道 `y=±.03`。每条纵向边长 h=1/24 固定。纵向切角 θ₀=0 固定以消去整体刚体运动，剩余 23 个角为求解自由度，首端位置固定。顶点由局部边增量累加：

```
x[j+1]-x[j] = h cos θ[j]
z[j+1]-z[j] = h sin θ[j]
y[j,±] = ±width/2
E_curvature = B/(2h) Σ_j (θ[j+1]−θ[j]−κh)², B=.01
```

这是自然曲率的离散本构基准；单侧差异生长在这里没有另做双层材料推导，κ 本身就是明确指定的输入。有限角度使折角而非光滑曲率成为实际离散量。每个三角面在保存状态保持材料边长、面积和单片连接，整体可弯，不允许横向弯曲、面内伸长或扭转。因此梯度收敛只指这 23 个角度自由度，不能称自由 xyz 平衡。没有重力、摩擦、粘附、接触耗散、碰撞冲量、厚度偏置壳或完整 Hessian；稳定性全部为 `not_assessed`。B 是本实验独立本构系数，不替换或重解释旧 β；没有重复实现旧伸长/弯曲能量。

响应使用所有**无共有顶点**的三角面对的实际最近距离 d：

```
E_contact = K/2 Σ max(a−d,0)², a=.02, K=10
F_contact = −∂E_contact/∂P
```

用 VF、EE 和线段穿面特征求三维最近点，重心坐标分配梯度，角度链式法则将梯度传入求解。特征并列处可能不可微，返回一个活动分支梯度，不声称处处光滑。面对应计数是离散罚能，K 不对应物理接触压力、不具网格不变性。平片的最近非邻接面距离约 .0342，初始接触能与力严格为零。距 a 内才激活，距 .002 前硬保护，两者职责不同；有限罚能本身阻止不了隧穿。

## 路径保护的机制与不能跨越的边界

[`MODEL.md`](MODEL.md) 给出逐类证明与数值域。每次 BFGS 试探首先构造候选实际 XYZ，然后在**当前已接受 XYZ 到候选 XYZ 的线性顶点轨迹**上检查。只有 `certified` 才计算候选响应/能量并作 Armijo 判断。`unknown`、退化、预算耗尽或响应域错误一律拒绝；32 次回溯仍无法接受就保存失败并停止，不跳到下一载荷。

每个区间上，先用整个扫掠 AABB 给无共有点的面建立距离下界；未分开的对用中点几何提出固定分离轴。对该轴重验两端所有 9 个顶点差的外向舍入点积，正间隔约束在整个线性区间成立，因此覆盖 VF 与 EE，也覆盖只在中间穿越的情况。轴或最近点算错只能导致拒签，不能单独签发安全。细分只改变证书的分离轴，所有区间端点均从**原始轨迹**用外向区间运算生成，不把舍入后的子路径冒充原路径。

共边面须在整个区间有共同的正投影法向；共顶点面须有通过移动共有顶点的严格分隔平面；所有面须全区间不退化。它们**没有被忽略**。对拓扑共点/共边材料只证明离开共有单形后不重叠，不施加统一正间隙。因此 .002 仅指无共有点面，不能当作一般有限厚度壳证书。共边完全反折重合、共点近切无法分隔、过小面、坐标域外和预算不足均保守失败。

执行路径是上述折线，而不是角度线性插值的圆弧路径，也不是连续力学时间解。线性顶点段在中间可有小量暂态边长变化；只有保存的受约束状态严格等距。插值展示、重新网格化、换连接、突然改变固定点、未认证的重启、初态本已相交、外力驱动/步长跨越后再修复，都不能继承证书。接口可被新求解器复用，但该求解器每一条实际接受路径和初始化都必须过闸。

## 独立验证与反例

测试包含合法端点之间的 VF/EE 隧穿、线段穿面、共面重叠、共边折叠/中途面退化、共顶点重叠与近切、近平行、数值间隙恰好相等、超大偏置拒签、细分预算耗尽、伪造最近点见证不能签发证书、以及未认证候选不进入能量评估。独立解析 VF/EE 力、刚体协变、方向差分和角度链式差分验证响应。

审计重放**全部**试探的初态索引、候选、路径、接受/拒绝、能量与梯度条件，检验每条通过路径的证书区间完整覆盖 [0,1]，并从初始平片连续连接所有接受状态。全部受保护接受状态还用既有 `experiments/ear/collision.py` 独立静态实现交叉检查；这是辅助证据，绝不代替连续路径认证。对每个加载帧的最小间隙另用独立重心约束凸二次规划（SLSQP）核对，最大差约 4.46e-15；激活态接触方向差分最大差约 1.87e-12。精确有理数穿面判据只用于证明诊断对照确有交点；无见证仍是 unknown。

## edge 代表帧复核

![edge 原始 XYZ，红色标记朝下面，同相机等比例](data/v2/figures/edge.png)

`area-p16-b10` 的 q=.06/.12/.20 原始帧，朝下面数量分别 0/1/12，三帧均通过既有三维静态充分证书。测得非邻接面最小距离分别约 .0301860/.0301588/.0301034。q=.12 和 .20 的代表面是**反折但未发现静态相交**；q=.06 尚无朝下面。朝下面 ID、原始档案哈希、最近面与重心坐标在 [`edge.json`](data/v2/edge.json)。保留原坐标，不作刚体对齐或 z 缩放；这些帧的旧 XY unknown 并不是碰撞结论。

这三帧没有原试探历程，历史路径仍 `not_assessed`，原模型没有接触响应或物理厚度。禁止把本次静态复核倒推成旧加载的路径证明，也不能把窄片接触结果赋给原 edge 帧。

## 回读与后续使用

[`FORMAT.md`](FORMAT.md) 解释材料 ID、XYZ、试探和路径证据。图版选择实际状态，正交相机、同组公共范围、xyz 等比例；`figures/provenance.json` 绑定选择索引、相机、范围、原始档案和 PNG 哈希。没有坐标改形、虚构中间帧或厚度绘制。`manifest.json` 将数据、图与实现/独立核验代码绑定；`seal` 只读检查内容，不把哈希当作物理正确性证明。

下一阶段可用 `PathGuard(F, V, options).certify(current, trial)` 包住新的能量无关线搜索，并将 `ContactPenalty.evaluate(P)` 的能量与梯度加到唯一原始 `Sheet.evaluate` 的返回值上。必须保留初态认证和所有试探检查；在自由 xyz、非规则网格、复杂生长、更多圈数或不同材料参数上重新验证，不继承本基准的收敛、稳定性或物理解释。

原核验器后续版本的数值凭据见 [`verification/archive-platform-followup.json`](verification/archive-platform-followup.json)：保留原档完整异机复核与原始证书差异，不保留机器测试或传输记录。共有区间下界改为 `1.0` 的真实证书反例已被拒绝。前一份 `archive-platform.json` 保留为首次验证记录。
