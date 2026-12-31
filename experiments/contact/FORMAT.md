# 可回读数据格式 · contact v1

所有路径相对结果根目录；同一结果目录同时包含 on、guard_only、off 的全量历史。NumPy 读取一律 `allow_pickle=False`，JSON 不允许 NaN/Infinity。

`config.json` 固定输入：窄片段数/长宽/弯曲系数，全部加载曲率，保护间隙/几何余量/面积下限/细分预算，排斥距离与刚度，优化容差和迭代限。`source_sha256` 绑定求解和接触代码及 uv.lock；`physical_thickness: null` 明确没有厚度标定。

各组 `history.npz`：

| 数组 | 形状 | 含义 |
|---|---|---|
| `X` | (50,2) | 原始材料 (s,y)，行号就是持久顶点 ID |
| `F` | (48,3) | 始终相同的有向材料三角面顶点 ID |
| `states` | (N,50,3) | 初始平片 + **每一个**实际接受的 XYZ 状态，未渲染处理 |
| `angles` | (N,23) | 对应状态的自由纵向切角，θ₀=0 另行固定 |
| `trial_angles` | (T,23) | 按执行顺序保存每次试探，包含所有拒绝，不是只存加载末态 |

`history.json.frames` 每个实际加载末态给曲率、`state` 索引、弹性能、接触能/激活对数/xyz 梯度范数、总能、受约束总梯度∞、独立 `force_converged`、退出原因、静态证书和 `stability: not_assessed`。没有 SciPy success 冒充平衡；BFGS 为实验内明确线搜索。失败的加载保留而停止受保护路线。

`history.json.trials[j]` 与 `trial_angles[j]` 一一对应，给加载索引、迭代、回溯次数、唯一 `from_state`、候选能量（保护失败未评估时为 null）、源能量、梯度与试探角增量的点积、接受标志、`decision` 和完整 `path`：

```
P_start = states[from_state]
P_trial = Strip(**config['strip']).positions(trial_angles[j])
P(t) = (1-t) P_start + t P_trial
```

只有 `accepted` 的候选才进入 `states`。路径 `status=certified` 包含全部叶时间区间、各叶非邻接间隙下界、整步最小下界、访问结点数和作用域；`unknown` 只记录已证明前缀、失败原因/区间，不允许执行；off 的 `disabled` 明确没有保护。候选 XYZ 可从保存的角度与冻结本构确定性重建，不依赖外部状态或文件。

`audit.json` 重放每条试探并独立重算加载帧测量，保留最近面 ID 与两侧重心坐标、独立三维静态结果、实测最小间距、力与能量、差分/QP 最大差，以及固定状态开关干预。`proper_intersection_witness` 若存在，则保存严格线段穿面的精确有理数 t 与重心坐标；没有这个见证不意味无交。该单侧谓词不处理共面情况。运行时间不参与结果相等比较。

`edge.json` 直接绑定既有 `experiments/edge/data/v1/runs/area-p16-b10/history.npz` 的哈希。帧号 2/3/4、实际 q、朝下面 ID、最近面/重心点、三维静态充分证书、`path_status=not_assessed` 均可由原始档案回读。没有重写 edge 档案。

`figures/provenance.json` 保存图版选择的组/曲率/实际状态 ID、相机、xyz 公共范围和 box_aspect=[1,1,1]、未改坐标声明、NPZ/PNG 哈希；局部图的 xyz 范围另存且各对照一致。edge 图同样等比例，范围另存。厚度没有被绘制出来。`manifest.json` 绑定所有结果文件和相关实现/独立核验代码，检验器只读校对，物理正确性另由路径机制和独立证据承载。

`experiments/contact/verification/v2.json` 是更新核验器后的独立来源记录，不在历史结果目录中。格式为 `schema: folds.contact.verifier/1`、`archive_manifest_sha256`（原始 v2 manifest 全字节哈希）与 `source_sha256`（当前 `seal.manifest()` 的完整来源映射）。`seal --verifier-manifest <path>` 同时检查原 manifest 身份、全部原证据文件、未改变的历史来源和全部当前来源；仅 seal/audit 与新增核验测试允许版本差异。没有跳过来源核验的选项。运行要求与正常复核命令见 [README.md](README.md)。

从任意材料点回读的例子（在仓库根）：

```python
import json
import numpy as np
from pathlib import Path
root = Path('experiments/contact/data/v2')
a = np.load(root/'on/history.npz', allow_pickle=False)
m = json.loads((root/'on/history.json').read_text())
f = m['frames'][-1]
vertex = 48
print('material ID, X, actual XYZ:', vertex, a['X'][vertex], a['states'][f['state'], vertex])
print('all accepted XYZ for that same material point:', a['states'][:, vertex])
print('triangles containing it:', np.flatnonzero((a['F']==vertex).any(1)))
```
