# folds.coil/1 数据回读

每个案例都是独立从平片开始的路径，目录身份不是未来帧重启。

- `config.json`：模型版本、材料网格/方向/夹持定义所需参数、D、可选边缘自然长度、所有指定κ、响应开关、GuardOptions、激活/罚系数、BFGS参数及模拟源码/锁文件 SHA256。源码哈希不含图版/审计脚本；这些由总 manifest 绑定。
- `history.npz`：无 pickle。`X[V,2]`固定材料坐标；`F[T,3]`固定定向三角连边；`states[S,V,3]`包含原始平片state0和每次实际接受后的原坐标；`proposals[Q,V,3]`按试探顺序保存所有候选。没有角度运动学、目标XYZ、插值或重启块。加载帧只是states中的索引。
- `history.json`：`initial_certificate` 为原始平片静态认证；`trials[q]`对应第q个proposal，保存`load_index`、iteration/backtrack、`from_state`、完整path证书、能量/方向导数、accepted与decision。拒绝的proposal从不成为下一步源状态。第n个接受试探恰好产生state n（n从1起）。未认证候选的energy为null，不经过弹性能与接触响应评估。证书leaves是时间区间的严格连续覆盖；失败证书的前缀不是执行许可。
- `frames[i]`：第i个实际尝试的指定κ、state索引、两项弹性能/接触能/自由总梯度、接触XYZ力范数、退出原因与`force_converged`。未达容差停止，不再生成后续载荷。中间迭代是可执行几何，不自动是平衡。所有`stability=not_assessed`。自定义BFGS不使用SciPy success。审计逐载荷从实算梯度和试探组重建退出：只有接受才能进入下一迭代，线搜索失败须有完整28次拒绝，迭代上限须用尽maxiter；iterations为零起始循环索引。末次接受后达到容差也可能仍按iteration_limit退出，因为容差在下一轮开始检查。无试探的梯度退出、帧外试探与截断末组均核验。
- `audit.json`：重放报告。每帧独立静态证书与全局/远处最小距离；面ID、实际/材料重心点、重心权重；`geometry.active`指纯几何d<.018的集合，**响应关闭时也可非空**，不表示实际施加了接触力。实际响应激活数以`frames[i].contact.active_pairs`为准。`remote`要求两片所有材料顶点间最小距离>.30，求解器不按此筛选。
- `intervention`：在同一末帧的归一化弹性自由下降方向，比较开关响应的导数及微步能量；`path`单独判断微步能否执行。失败末态上的未认证虚拟微步不属于求解路径，不是可用平衡，不能作合法几何展示。所有实际执行路径仍只来自history接受链。
- `display.json`：由study导出的加载帧；每个case绑定config、原history哈希、原X/F。`xyz`仅对收敛帧保存与NPZ完全一致的原坐标；失败帧为null。响应关闭的`active_faces=[]`，不将纯几何近对渲染成排斥激活。
- `figures/provenance.json`：图名→case/κ/state/相机/坐标范围。所有范围按真实xyz尺度使用相同比例；局部图只是裁剪/等比放大。纯数值诊断图可包含明确标记的停机点，曲线连接不是三维路径插值。
- `comparison.json`：共同载荷下原顶点坐标的RMS及最大差（未作事后旋转配准），以及末态间隙。夹持点在连边对照中保持一致。
- `recompute.json`：代表从平片重算的全数组与判定比对结果和可离线复算命令。
- `browser.json`：真实浏览器上传、交互和布局检查。截图保存在核验命令的输出目录，研究图版直接从NPZ绘制。
- `manifest.json`：除自身外的数据文件及相关源码的完整SHA256。seal先核对display与NPZ，不以哈希代替语义核验。audit/seal拒绝Python优化模式，检查不能被`-O`静默剥离。

硬保护.002是非共有点面对沿接受线性XYZ段的保守下界阈值；实际三角间距是浮点几何测量；.018是软能量激活距离；真实物理厚度为null。三者不得互换。共有点/共边面只给离开共有单形的零厚度分离保证。
