# Attachment 数据契约 v1

`data/study.json` 定义六套矩阵，`restart_of` 明确原矩阵。各矩阵 `index.json` 列出 case、完整 config、实际帧记录和耗时（秒）。空重启矩阵也有 index，表示没有符合重启条件的原始失败。F/G 名字表示整段宽度；config 中 attachment / growth_attachment 是半宽。

每个 case 有四个文件：

- `history.npz`：共享 `folds.history/1`，float64、无 pickle。材料 X[V,2]，三角索引 F[T,3]，fixed、fixed_positions，边界索引；逐帧 P[K,V,3]、initial[K,V,3]、face_lambda[K,T]、完整 gradient[K,V,3]；每帧 `iteration_trace_i[I,3]` 为迭代末态伸展能、弯曲能、自由梯度无穷范数。它不是每次线搜索试探坐标的记录，不担保求解内部运动无交。
- `history.json`：配置、软件版本、帧记录、extra 中的耗时／扰动／求解选项及 provenance。帧包含零基 `load_index`、q、c、目标面积、目标面积比、solver 的 SciPy success/status/message/iterations/evaluations、独立力容差判定、能量、ear_observation、ear_geometry、lab 投影 geometry、display_valid、invalid_reasons 和 stability。目标面积不是实际三维面积。
- `inputs.npz`：下面列出的全部输入字段，包含**所有指定载荷**，即使求解较早停止。重启也保留原初始噪声作为配置输入，但不重新施加；实际加载由 initial 和 provenance 决定。
- `trajectory.json`：minified JSON，`folds.attachment.browser/1`，可直接 JSON.parse。复制 X/F/fixed/fixed_positions/rim、下列输入字段、实际逐帧 P/face_lambda/frames 和 provenance。浮点为保存的 float64 十进制，无降采样、插值或量化，不需 NPZ 或 Python 即可浏览。P 是 lab 坐标；若显示端刚体对齐，须说明使用 ear 同一核心拟合。载荷 q 不是生物时间。`display_valid=false` 或帧不存在时不得作为该载荷有效平衡展示。

## 输入字段

| 字段 | 尺寸／单位 | 语义 |
|---|---|---|
| face_area0 | T，长度² | 离散材料面面积 |
| face_distance | T，长度 | 到指定 G 参考边界线段的距离；交叉组不是实际天然自由边距离 |
| growth_profile | T，无量纲 | exp(-d/w)，所有面严格大于零 |
| fixed_mask | V，布尔 | 实际位置固定集合 |
| growth_reference_fixed_mask | V，布尔 | 仅用于排除 G 参考边的顶点集合，不进入力学约束 |
| free_edges / fixed_edges | E×2，顶点 ID | 实际力学自由／附着材料边界边 |
| growth_reference_edges / growth_excluded_edges | E×2，顶点 ID | 指定生长距离的参考边／被排除边，分别保存以核对人为分区 |
| noise_full_z | V，长度 | 按全部材料点 ID 生成的镜像后 iid 场 |
| noise_applied_z | V，长度 | 上一字段经实际 fixed_mask 清零后的首步扰动 |
| face_lambda_schedule | Q×T，无量纲 | 每个指定载荷的自然**长度**倍率，不是面积倍率 |
| growth_amplitudes | Q，无量纲 | 每个指定载荷匹配总自然面积的 c |
| target_area_schedule | Q，长度² | 每个指定载荷 Σ A0 λ² |

面积增量的基部诊断区固定为面质心 `|x|≤.5, y≤.125`，只用于汇总 `input_redistribution`，没有进入能量。`growth_reference_fixed_mask` 不是零生长掩膜；不存在预设硬性生长带截断。

## 测量、有效性与来源

`ear_observation` 继承 [ear 契约](../ear/FORMAT.md)，额外 `common_band_dihedral_rms_deg`／`common_interior_dihedral_rms_deg` 用同一个窄附着参考的材料距离带 d<.12／其补集。原 `rim_dihedral_rms_deg` 用每组实际自由边。二次背景特征值是材料坐标位移描述，无物理曲率或二阶稳定性含义；`bowl_same_sign` 也不是“自然木耳杯形”的自动标签。

`display_valid` 同时要求独立力容差和当前静态零厚度无交证书。`stability=not_assessed`、`contact=not_modeled`。unknown 保留原证书诊断，表示未能证明无交，不等于实际相交。

重启的 provenance 为 sibling `source_matrix`、`source_case`、原始末帧 `source_frame`、绝对载荷序号 `source_load_index` 和源 history 文件 SHA256。首帧 initial 必须与源 P 的末帧逐点相同；不额外施加 noise。原始组 provenance 为空对象。

`comparison.json:rows` 给每个 case 每个指定 q 一行，优先有效原帧，再取同载荷有效重启；没有有效者保留同载荷无效帧，完全没有则 frame/source/directory 为空。每行附真实目录、帧号、力容差、几何、稳定性和指标。`failed_or_uncertified_frames` 另列所有失败，不被回退选择抹掉。`factorial` 只在四组同 q 都有效时算差分与交互项；有符号 cup_depth 的差受镜像分支影响，不能作为同向背景出现与否的代理。

`legacy_input_path_checks` 逐项比较 ear 现存匹配组：材料点、三角形、固定集合、全载荷 λ／目标面积、原先噪声映射、求解选项、各载荷原帧／重启及有效性；哈希绑定旧源。原 v1 中没有 F10-G10 的 backward 对角线组，也没有交叉两组；缺组不补造。`input_redistribution` 给固定材料基部区的目标面积再分配。`figures/scale.json` 保存图版统一显示参数和全部三维 panel 的回读索引。
