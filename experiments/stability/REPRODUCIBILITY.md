# 跨线程复验：固定证据方向，独立重求最低谱

2026-12-29，在 aef6f74 的原始四例上确认：Owner 的错误来自**对同一 Hessian 新求出的特征向量重算旧方向记录**。线程设置改变 Accelerate LAPACK 的数值路径，近简并方向发生基底漂移，简并方向可作明显正交旋转。源坐标、载荷和 Hessian 没有变化。修复后原研究结论保留；两个三波末态的软方向仍记为未分辨。

## 环境与定位证据

`uv sync --locked` 的 worktree 环境和主仓既有环境均为 Python 3.12.11、NumPy 2.3.5、SciPy 1.17.0（macOS arm64）。两个环境的 NumPy 原生扩展 SHA256 都是 `96ce8cda1e4f1a3107e5c945b68bcd970c3de09019fc19beda4cc0319609de09`，SciPy LAPACK 扩展都是 `3e56b0eee80ca140675089443c925cc7a9e91fbc5b6e3d8d908b009dfcf146cd`。NumPy 和 SciPy 的构建配置都指向 Accelerate。这里的复现差别不是包版本或独立安装的二进制差别。

原 README 的 `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1` 没有将 Accelerate 限为单线程。未设置 VECLIB 时，新方向逐字段符合旧记录；加入 `VECLIB_MAXIMUM_THREADS=1` 后，在 worktree 和主仓解释器都精确出现：

```text
source_diagnostic/phase_overlap/1:
7.109119979434309e-07 != 7.109072491691404e-07
```

绝对差 `4.74877e-12`，相对差约 `6.68e-6`，超过旧比较器的 `2e-6` 相对公差。最初核验只到第一例，掩盖了后续类似错误。八张解析 Hessian 在两个线程设置下的字节哈希**全部相同**，见 [matrix-default.json](revalidation/matrix-default.json) 与 [matrix-veclib.json](revalidation/matrix-veclib.json)。因此误差定位在相同矩阵的求谱及其方向消费者。

下面的最大值均遍历源/末态及最低 12 模。[完整漂移报告](revalidation/drift-veclib.json) 含每个失败字段、新旧值、简并簇的相位投影范数及归档方向复算结果。`δV` 对每一列消除符号后取最大 L2 距离；子空间量为 `∥V_new−V_old(V_oldᵀV_new)∥₂`，不会把簇内旋转算成子空间丢失。

| 案例 | 最大谱值变化 | 源 / 末态最大 δV | 最大最低12维子空间差 | 旧比较器超差字段数（源 / 末态） |
|---|---:|---:|---:|---:|
| map-b200u-s7 | 1.44e-15 | 2.20e-5 / 1.265 | 3.92e-12 | 10 / 13 |
| sensitivity-halfstep | 1.37e-15 | 2.17e-6 / 8.87e-7 | 5.77e-13 | 7 / 7 |
| map-b50u-s7 | 8.69e-16 | 2.17e-6 / .365 | 9.67e-12 | 6 / 12 |
| map-b50u-s19 | 1.54e-15 | 9.21e-9 / 9.91e-9 | 5.55e-13 | 8 / 9 |

五波源点一对谱的间隔只有约 `1.04e-11`；末态多对谱在舍入尺度内简并。特征值可靠不意味着逐列特征向量可靠。相位小投影、方向 HVP 和小步长能量差分都可能因此超过旧逐字段阈值。最明显的能量曲率差约 `4.34e-11`（h=1e-4），远小于该项已记录的能量相消尺度。不能通过放宽所有字段阈值，或把记录换成新向量的试探，消除这个语义错误。

## 核验机制

- 从原档案精确读取网格、源坐标、面载荷及 NPZ 的全自由 xyz 向量；逐项检查固定点、自由坐标顺序和文件身份。
- 新组装解析 H，仍以生产 `evr` 和独立 `evx` 重求最低谱。供入向量须满足正交性和 Ritz 残差，且供入的有序谱须符合独立最低谱。旋转简并簇可以通过，遗漏更低模态的完美 Ritz 对仍会失败。
- 相位投影 `|tᵀv|`、方向力、Rayleigh、未分色梯度差分和完整能量 ±h 差分，全部对**归档向量**重新计算。归档每个方向的记录仍逐字段核对。对简并簇 `V_C→V_C R`，单列投影变化，只有 `∥tᵀV_C∥₂` 对旋转不变；有限幅试探还包含高阶项，不是只由二次谱值决定。
- 分色共享梯度 Richardson Hessian、不同驱动的完整最低谱、未分色方向外推及完整能量差分继续独立执行。通用 `compare` 的 `rtol=2e-6, atol=2e-13`、谱差 `1e-11`、向量残差 `1e-10` 和正交性 `1e-8` 门槛均未放宽。
- Newton 回放的 `soft_force=vᵀg` 只比较绝对值，因为一维向量符号任意；其大小、是否采用 gauge、坐标、步长、能量、全自由力及退出状态仍核对。没有按谱符号预设验收答案。

## 四例结论为什么保留

下表取实际 `VECLIB_MAXIMUM_THREADS=1` 的新核验结果；矩阵和方向尺度仍是经验分辨尺度，不是严格区间证明。源 / 末态之间是原实验真实扰动、松弛、修正的结果，复验没有重新生成求解中间态。

| 案例 | 源 λ₁ | 末态 λ₁ | 末态矩阵尺度 / 方向尺度 | 保留的结论 |
|---|---:|---:|---:|---|
| map-b200u-s7 | −3.48599e-8 | +1.38041e-7 | 2.18e-9 / 2.33e-12 | 源方向可辨负；五波末态可辨正 |
| sensitivity-halfstep | −3.87501e-9 | +3.63e-15 | 2.17e-9 / 2.39e-12 | 源方向可辨负；三波末态软方向未分辨 |
| map-b50u-s7 | +5.21181e-7 | +5.37212e-7 | 2.25e-9 / 2.35e-12 | 四波源、末态均可辨正 |
| map-b50u-s19 | −9.82257e-10 | +2.61710e-13 | 2.23e-9 / 2.44e-12 | 源方向可辨负；三波末态软方向未分辨 |

跨线程的谱值变化 ≤1.54e-15，远小于以上分辨尺度。五波/四波末态最低正值约为矩阵尺度的 63 / 239 倍；两条三波末态最低值分别约为方向尺度的 .0015 / .107 倍，不能因正号升级为严格稳定。三波第二值约 1.50e-5、3.34e-6，与矩阵尺度分离。四例末态全自由力、源负方向的双侧真实降能、原松弛退出字段、Newton 回放、显示坐标和几何证书均通过核对。局部性、残余力及无接触响应的边界继续以 [RESULTS.md](RESULTS.md) 为准。

## 证据身份与回归

原 `data/v1/manifest.json`、所有生产 JSON/NPZ、显示数据及 `verification.json` 均保持原字节。新 [verification-lineage.json](data/v1/verification-lineage.json) 绑定原 manifest、当前 verifier 哈希以及 [旧 study.py 字节快照](producer-v1/study.py)；快照只用于回验生产代码身份。核验不导入它，也不依赖 Git 历史或外部仓库。未知实现变更仍会失败。新运行由当前实现直接产生自己的 manifest，无需借用旧身份。

实验回归覆盖完整档案的无写入核验、真实简并簇旋转/符号翻转后的核验、损坏特征对、遗漏最低模态、错误相位投影、伪造曲率/结论、源码演进链及 Newton 方向符号。损坏注入测试会同步更新文件哈希，确保拒绝来自数值机制。测试没有把四例答案的正负号硬编码成通用验收条件。

实际命令（仓根运行，输出使用新目录）：

```sh
uv sync --locked
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked pytest -q experiments/stability/
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 uv run --locked pytest -q tests experiments/ring experiments/ear experiments/stability
uv run --locked python -m experiments.stability.reproduce --out outputs/stability-recheck
mkdir -p outputs/stability-probes
env -u VECLIB_MAXIMUM_THREADS OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.stability.drift --report outputs/stability-probes/readme.json
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 uv run --locked python -m experiments.stability.drift --report outputs/stability-probes/veclib.json
```

`reproduce` 顺次启动两个独立 Python 进程，分别取消 VECLIB 设置、设为 1。实际安装环境对比可再运行 `reproduce --python <已有环境的绝对解释器路径> --out <另一新目录>`，无需修改该环境。当前交付不保证所有平台的新求解轨迹逐位相同；保证的是归档方向记录有明确对象、最低谱独立审计没有退化。

实测四次完整核验均 `passed`、`cases=4`，每次覆盖源/末态共八组诊断；主仓解释器与 worktree 解释器在同一线程设置下的报告内容完全一致：

| 解释器环境 | README 原设置 | 加 VECLIB=1 |
|---|---|---|
| worktree 新同步环境 | [四例报告](revalidation/recheck-worktree/readme.json) | [四例报告](revalidation/recheck-worktree/veclib-1.json) |
| 主仓既有同版环境 | [四例报告](revalidation/recheck-main-env/readme.json) | [四例报告](revalidation/recheck-main-env/veclib-1.json) |

相对归档 `evr` 谱，新独立 `evx` 谱差最大分别为 `1.53e-15`、`1.50e-15`；向量残差最大分别为 `6.77e-15`、`6.74e-15`；显示 float32 坐标误差均 `5.89e-8`。公开快照保留上述数值报告，排除进程清单与机器测试日志。表中结果描述原验证版本，不代表公开快照已重新执行完整测试。复现使用上面的仓内相对命令；科学原档 `data/v1/` 保持原字节。
