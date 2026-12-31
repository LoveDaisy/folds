# 下游复用约定 v1

本阶段的共享文件为 `src/folds/`、`pyproject.toml`、`uv.lock`、`configs/`、`tests/` 与本说明。后续圆环扫描仅添加 `experiments/ring/`，局部附着薄片仅添加 `experiments/ear/`；各自拥有其中的脚本、说明、测试和展示数据。两条实验线均通过已安装的 `folds` 包导入公共 API，不需要改共享文件、另抄能量实现或改根 README。可用 `uv run --locked pytest experiments/ring/` / `experiments/ear/` 单独验收。新依赖先在实验内部消除；共享语义变更应独立版本化后再汇合。

## 最小调用

```python
import numpy as np
from folds.mesh import Mesh
from folds.energy import Sheet
from folds.solver import SolverOptions, relax
from folds.history import History

# 所有输入均可由实验自己的网格/材料域构造器替换。
X = np.array([[0., 0.], [1., 0.], [0., 1.], [1., 1.]])
F = np.array([[0, 1, 2], [1, 3, 2]])
fixed = np.array([0, 2])
fixed_positions = np.c_[X[fixed], np.zeros(len(fixed))]
mesh = Mesh(X, F, fixed, fixed_positions)
sheet = Sheet(mesh, beta=2e-4)
config = {"schema": "folds.config/1", "experiment": "custom", "seed": 17,
          "beta": 2e-4, "growth": [0.02, 0.04],
          "growth_definition": "lambda_f=exp(g*[1,2])",
          "noise_sigma": 1e-3}
history = History(mesh, config)
rng = np.random.default_rng(config["seed"])
P = mesh.flat()
for g in config["growth"]:
    lam = np.exp(g*np.array([1., 2.]))  # 可替换成任何正的逐面长度场
    initial = P.copy()
    initial[mesh.free, 2] += rng.normal(0, config["noise_sigma"], len(mesh.free))
    P, grad, stop, trace = relax(sheet, initial, lam,
        SolverOptions(ftol=0., gtol=2e-8, maxiter=24000, maxfun=30000))
    history.append(P, initial, lam, grad, {"g": g, "solver": stop}, trace)
    if not stop["force_converged"]:
        break  # 保存失败，不能继续把未验证帧当平衡
history.save("outputs/custom")  # 必须是新目录，避免覆盖证据
```

`Mesh` 接受任何有限二维材料坐标、合法 CCW 非退化三角网格、任意固定顶点集合及其三维指定位置。固定集合在一次历程中不变；更改集合应新开历程并记录转移。`boundaries` 可放命名顶点集合；`material_angles` 仅在圆环材料角分析中可选。通用网格不必定义外缘或角度。全部固定或无自由高度的刚性系统不应调用特征谱求解；它不属于探索松弛问题。

`Sheet.evaluate(P,lam)` 不施加边界，返回 Es、Eb、完整 V×3 梯度。`relax` 在自由坐标上优化并恢复固定点；可在实验中更换加载序列、扰动或求解器，但始终调用此能量。`height_hessian`/`spectrum` 适用于 z=0、固定 z=0 且当前 XY 保向的平面分支；自由刚体零模不自动剔除，实验需明确 gauge。浮动网格的近零谱不能照搬固定环的符号判据。生长目前仅支持逐面各向同性 λ，自然曲率或各向异性需要正式更新模型版本。

## 档案格式

每次历程目录由 `history.json` 和 `history.npz` 组成，schema=`folds.history/1`；不需要外部文件、绝对路径、pickle 或 scratchpad。`load(path)` 返回字典和元数据。数组中 T 为加载帧数、V 为材料点数、M 为三角面数：

| 数组 | 维度 | 含义 |
|---|---|---|
| X / F | V×2 / M×3 | 原始材料点、永久连通性；顶点下标就是材料 ID |
| fixed / fixed_positions | Nfix / Nfix×3 | 固定点索引与指定位置 |
| boundary_* | 任意长度 | 输入边界组，不重新按当前几何分类 |
| material_angles | V 或空 | 输入材料角，单位弧度 |
| P | T×V×3 | 每个加载步末态三维坐标 |
| initial | T×V×3 | 同载荷下松弛前实际坐标；包含所有扰动 |
| face_lambda | T×M | 每步实际逐面长度倍率 |
| gradient | T×V×3 | 末态完整能量梯度；自由部分取 mesh.free |
| iteration_trace_i | Ni×3 | 第 i 步每次接受迭代的 Es、Eb、自由梯度无穷范数 |

完整历程指每个加载/诊断帧的完整三维材料坐标；不是求解器所有线搜索试探点的轨迹。迭代迹保存标量，原始输入与末态均可复算。

JSON 中 config 保存版本、网格参数、seed、加载与扰动约定；software 保存 Python、NumPy、SciPy 和包版本。每帧 solver 保存分项能量、自由梯度、选项、退出码、退出原因、迭代/函数次数、success、force_converged。validity/geometry 分别记录固定位置误差、有限性、稳定性是否评估、接触未建模以及投影无交证书。所有数值都是真实求解结果；未收敛允许留档但不得标为有效平衡。

圆环观测按**原始材料角**排序，确认整圈等间距后才做 FFT。外缘去均值高度 RMS<.001 时 visible_k=null；raw_spectral_peak 仅作噪声诊断，不得直接作为展示褶数。偏移平均高度不算起伏，强非周期形状的一个谱峰也不等于完整形态描述。下游展示可从 `P[:, outer, 2]` 与 `material_angles[outer]` 直接回到材料外缘。

诊断另存 `spectrum.npz`：常规平面分支帧的前 12 个特征值和自由高度特征向量（shape T×Nfree×12）；`refinement-beta-*` 历程保存二分细化的完整坐标与前 2 个特征对（shape T×Nfree×2）。与相应 `history` 的帧顺序一致。符号变化二分记录在 `diagnosis/summary.json`。restart 历程第 0 帧为面内平衡、第 1 帧为同载荷扰动后松弛、第 2 帧（如有）为保留原始近似平帧面内坐标的重启结果。

## 运行与失败约定

CLI 中 legacy 允许原型 success 继续，但独立保留 force_converged=false。improved 对未达力容差或已知负曲率却无法分辨能量下降会显式失败；不是自动宣布稳定。maxiter/maxfun、异常线搜索、退化面等原因均不可改写成“收敛”。`folds verify` 的 audit=passed 表示档案数值和声明相符，不会将 legacy 已记录的缺陷抹去；报告的 known_limitations 必须保留。所有命令写新目录，不覆盖既有历程。

## 评审修正：legacy 证据的来源边界

`diagnose --legacy` 在创建输出目录或开始求解前，核对实际档案的 X/F、固定集合/位置、边界组、材料角、β、逐帧 λ、完整帧数、载荷顺序以及目标帧和后继帧的可用性。相同顶点/面数量但不同对角线也会拒绝。seed 等实际来源参数保存在 `extra.legacy_source.config`，不以新配置代替来源配置；同时保留软件版本、原 JSON/NPZ 的 SHA256、目标/后继帧下标和载荷。探针 NPZ 额外保存后继帧原坐标，使其缩放可独立复算。

审计检查逐帧数组/谱/迭代迹的帧数，重算全部外缘观测，按统一的 ±1e-9 高度曲率判据核对声明，并拒绝为非平面帧宣称已评估稳定性。若被审计树中同时包含 legacy，审计还会核对来源哈希和原始两帧；单独审计 diagnosis 时以嵌入的来源配置、坐标和逐面载荷检验一致性，无法替代外部原档案的身份核对。

## 第二轮评审修正：最低谱与探针结果

谱审计不再以特征对残差和正交性推断“最低”：对每个重建的 Hzz，使用与生成器 evr 不同的 evx 驱动独立求出前 k 个特征值，要求归档谱有序、与独立最低谱一致，并以独立最小值核对曲率标签。`max_low_spectrum_error` 记录两者最大绝对差；仍保留残差、正交性和完整能量差分检查。

通用探针审计以重算 ΔE 和归档值一致为条件，报告 `energy_decreased`，允许未降能结果通过一致性审计。原 80×9、seed 7 实验的两项负号是指定基线回归，不是其他网格的前置条件。来源必须声明原型逐步高度噪声加载协议；improved 协议在求解前被拒绝，实际 seed 和加载步长仍可变化并留档。
