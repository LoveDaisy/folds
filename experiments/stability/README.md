# 非平面局部稳定性

跨线程复验修复、量化误差与实测记录见 [REPRODUCIBILITY.md](REPRODUCIBILITY.md)。结论见 [RESULTS.md](RESULTS.md)，简短机器摘要为 [data/v1/summary.json](data/v1/summary.json)，实际三维曲面见 [data/v1/surfaces.png](data/v1/surfaces.png)。此目录独立添加实验，调用共享 `folds.energy.Sheet`；不改变 ring 旧报告或原始档案。

在仓库根目录运行，全部输入在仓内：

```sh
uv sync --locked
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked pytest -q experiments/stability/
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.stability.study verify --out experiments/stability/data/v1
```

macOS Accelerate 单线程设置也可直接核验同一四例：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 uv run --locked python -m experiments.stability.study verify --out experiments/stability/data/v1
```

核验默认只打印结果；`--report <新文件>` 可留取报告，拒绝覆盖已有文件。一次运行两个独立进程，分别使用 README 的原设置和 `VECLIB_MAXIMUM_THREADS=1`：

```sh
uv run --locked python -m experiments.stability.reproduce --out outputs/stability-recheck
```

输出目录必须不存在；其中 `readme.json`、`veclib-1.json` 是完整数值报告，`processes.json` 记录实际命令、退出码、版本和已安装 NumPy/SciPy 扩展字节身份。可用 `--python /absolute/path/to/python` 对比另一个现有环境；这不是运行所需依赖。

完整重建使用新目录，不覆盖旧证据：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.stability.study run --out experiments/stability/rebuilt-v1
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.stability.study verify --out experiments/stability/rebuilt-v1
uv sync --locked --extra plot
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.stability.figures experiments/stability/rebuilt-v1
```

原档案的完整加载路径若要重新求解，仍用 `experiments/ring/README.md` 的命令；本实验重建以其冻结的双精度坐标为指定输入，诊断 g=.18 后始终保持同一逐面 λ。Python、NumPy、SciPy 使用现有锁定环境。`OPENBLAS_NUM_THREADS` 不控制本机的 Accelerate；`VECLIB_MAXIMUM_THREADS` 会改变其 LAPACK 归约路径。跨环境不保证新求的特征向量基底、符号或非线性轨迹逐位一致。

## 坐标、范数与边界

四例由 [config.json](config.json) 精确指定。每个 `<id>.json:source` 给出相对仓根的原档案路径、`history.json/npz` SHA256、零起始帧号、g、β、seed。网格由该档案的 `X,F,fixed,fixed_positions` 直接读取，不重新生成替代网格；逐面 λ 同帧读取。80 个内圈材料点的 xyz 全部固定，法向未夹持，外缘自由；800 个总点、720 个自由点、**2160 个自由 xyz 分量**。所有自由面内与面外耦合都保留。

特征向量采用 `P[mesh.free].ravel()` 的欧氏节点坐标范数，无质量或几何权重，∥v∥₂=1。坐标单位为初始外半径，能量使用原模型单位，β 是无几何权重的离散参数。每份 NPZ 明存 `free` 和全节点扁平坐标中的 `free_dofs`，不得把本谱与旧的纯 Hzz 谱直接混用。

## Hessian 的机制与复核

`diagnostic.analytic_hessian` 仅计算共享能量的二阶导数，所有能量与一阶梯度一律由 `Sheet.evaluate` 得到。拉伸项对共享的 `G=(w/2)TᵀCJ` 求导；法向使用 N=u×v、s=∥N∥、n=N/s：

- Nₐ=uₐ×v+u×vₐ，Nₐᵦ=uₐ×vᵦ+uᵦ×vₐ；aₐ=n·Nₐ。
- nₐ=(Nₐ−n aₐ)/s。
- nₐᵦ=(I−nnᵀ)Nₐᵦ/s − (Nₐaᵦ+Nᵦaₐ+n(Nₐ·Nᵦ)−3n aₐaᵦ)/s²。
- 每条弯曲边的二阶项为 β[(DnL−DnR)ᵀ(DnL−DnR)+(nL−nR)·(D²nL−D²nR)]。

每面 9×9 局部块、每相邻面并集至多 12×12 块散装到全空间，随后严格消去固定坐标。生产谱为最小 12 对、LAPACK `evr`；排序最低谱包括所有 xyz，未按高度或预期波数挑向量。

独立路径包括：

1. 只调用共享梯度的中心差分 Hessian。由面/相邻面支持建立列冲突图，保证同色列的行支持互不相交；本网格 51 色。h=2e-5、1e-5、5e-6 两次四阶 Richardson 外推，给出矩阵变化、反对称误差及与解析矩阵的∞范数差。
2. 对差分矩阵以另一 LAPACK 驱动 `evx` **重新求最低谱**。检查命令还重新组装解析矩阵并用 `evx` 求最低谱，拒绝遗漏更低模态的“完美 Ritz 对”。
3. 对最低两方向、相位切向和两个固定种子的普通全空间方向做**未分色**完整梯度 HVP、全能量 ±h 差分。最低两方向另用四级 h=.003,.0015,.00075,.000375 做四阶标量外推。
4. 已知正对照：无载平面、固定内圈的 16×3 环；已知负对照：同环在 g=.18 的面内松弛平面。并与共享的精确平面 Hzz 独立对照。测试还在随机非平面状态逐列验证完整 xyz Hessian，包含面内/面外交叉块。

`matrix_empirical_envelope` = max(10×解析/差分矩阵∞范数差，10×[两次差分外推∞差+反对称量+100ε∥H∥∞])，利用对称扰动的 Weyl 关系作为**经验分辨尺度**。它不是严格浮点区间界或区间 Hessian 证明。方向分辨尺度为 10×max(末两次未分色标量外推差、末次外推与解析 Rayleigh 差、100ε∥H∥∞)。方向负曲率能以更小的误差辨认，但不能据此为整个矩阵签发正定证书。

完整能量差分显式给出 `energy_roundoff_scale=32ε max(E)/h²`，没有把小步长相消误差当成真实曲率。大 h 的四次项可能掩盖负二次项；需看步长序列，而不能只看某一 h 的符号。

## 力残差与后续求解

原档案力容差约 1e-8，对相位软方向并不够。每例保留原坐标的谱、实际源梯度、以及进一步处理后的谱；记录三维位移、能量差、Hessian∞范数变化、最低值移动。**没有把原始坐标当成精确驻点，也没有用 g/λ 在近奇异方向虚构位置误差界。**这些是实际残差敏感性探针，不是覆盖某邻域的 Lipschitz 定理。

原坐标发现可辨负方向时，在配置的步长列表逐项计算完整能量的 ±h。只有平均能量变化为负且超过 64εE，并且至少一个符号实际降能，才接受扰动；线性残余力独自降能不会被当成负曲率实证。选择列表中首个通过的幅度和低能符号。所有尝试及真实初态保留。

随后用共享 L-BFGS 在同一 λ 下实际松弛，保留每次迭代的 Es、Eb、自由力∞、退出原因、SciPy success 和独立力容差。相对能量停机即使 success=true 也可能未达到力目标，如实保留。再做有步长上限和力范数回溯的带符号稀疏 Newton 驻点修正，最后检查全部自由力≤2e-12。

近零最低值 |λ|<1e-9 **且**该方向力分量<2e-13 时，Newton 修正可用带边框系统暂定 vᵀδx=0，避免除近零数导致相位漂移；每步是否使用、λ 和力分量均留痕。它只是一种数值求解规范，最终 Hessian 从未投影或删模，最终力检查也仍是全部 xyz。未达到目标或线搜索失败均有显式状态；Newton 不是只找极小的算法，不能凭“polish 成功”判断稳定。

复验中的新谱只用于核对谱值和完备性；相位投影、方向梯度、双侧能量和 HVP 都对 NPZ 中的**归档向量**重新计算。简并簇可任意正交旋转，即使只取绝对内积也不能逐列比较新旧基底；簇投影的范数才是该子空间的基底不变量。有限幅能量还含高阶项，不能因为二次特征值相同就把方向试探互换。Newton 回放仅对 `soft_force=v·g` 比较绝对值，因 v 的符号无物理含义；其余轨迹、全力和坐标检查照常执行。

相位方向取每一材料圆环的 Fourier 角导数，再减空间刚性 z 轴旋转，固定坐标置零后归一化。它只用于报告与软模的重合度；交替三角网格只有离散旋转对称，**高重合度不能把小负值豁免为精确对称零模**。

## 产物与展示读取

- `<id>.npz`：`P_source`、`P_perturbed`、`P_relaxed`（L-BFGS 原始停机）、`P_final`（Newton 后）、同载荷 `face_lambda`、源/末态最低 12 向量、`gradient_final`、自由 ID 和求解迭代迹。源网格始终回链仓内双精度档案。`P_perturbed` 在不需扰动时等于源坐标。
- `<id>.json`：源/末态完整诊断、双侧能量试探、接受扰动、原始退出原因、Newton 全步记录、残差敏感性与有效性边界。
- `manifest.json`：生产时的实现与锁文件身份，原始数值产物 SHA256；`verification.json` 是初版检查结果，保留原样。v1 新增 `verification-lineage.json`，绑定原 manifest 的 SHA256、当前 verifier 全套代码哈希和变更文件的生产者源码快照（`producer-v1/`，仅作身份档案，不导入执行）。未变文件仍须逐项匹配；未知代码变更会拒绝。新 `run` 直接绑定当前实现，不需要这条历史演进链。检查不重做漫长 L-BFGS 路径，但复算其终止能量/梯度、轨迹长度，重放 Newton，并重算所有谱/曲率/显示内容；完整 `run` 可重新执行求解。
- `summary.json`：四例的简短结果和 `display.json` 链接。`display.json`：共享三角面、固定 ID、材料角，以及 8 个表面（每例 source/final）索引；`surfaces.bin`：连续 little-endian float32 xyz，以 offset_bytes 和 vertices 读取，无重网格、平滑或高度缩放。双精度 NPZ 是权威。检查逐点比对 float32 转换并报告最大误差。
- `surfaces.png`：八个曲面的统一实际比例静态图，颜色只表实际 z；`figure.json` 留取帧、相机、轴范围与输入身份。

结论仅适用于此载荷、此边界、此离散能量附近的局部形态。不作全局能量最小、连续材料网格收敛、动力学吸引域、加载全程稳定或接触结论。几何证书只覆盖静态零厚度表面，不覆盖扰动路径或线搜索过程。
