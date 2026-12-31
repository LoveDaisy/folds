# 从一张平片到宽波、细褶、反折和相遇

木耳边缘的小卷曲常叠在更宽的起伏上；核桃与脑的表面又让人想到更深的折叠。这些相似给了我们问题，却没有给出同一种成因。[自然观察与反证条件](NATURE.md)保留了实物和文献的语境。这里先拿走生物细节，留下一张相连的平片：局部想多长一些，邻近材料却不能各自走开。我们要追问的是，多出来的自然面积放在哪里，会怎样改变后来长出的形状。

这份导览以提交 `2063eaa` 时仓内已合入的证据为界。先看同视角的真实差异，再沿材料点、输入和计算记录回查。圆环与扇叶研究等向面内生长；最后的卷带改用指定自然曲率，单独检验远处材料相遇后的排斥。它们没有实物定量拟合，不能合称一个已验证的生物生长模型。

## 1. 同一圈宽波，后来为什么长出了不同的边

![同一宽波状态后的两条实际路径；上排后段窄边生长，下排继续宽带生长](../experiments/fork/data/v1/figures/fork.png)

先纵向比同一列。左列 q=.06，两排是同一个已经形成宽波的状态；到 .08，上排外缘多出小起伏，内侧橙色材料圈仍保持较宽的波形。下排继续长大，外沿仍以宽波为主。再横向看上排，新增的细边没有把整个内区同比例切成细波。每格使用同一相机、同一长度比例，都是原始三角面，没有增高、平滑或补帧。平片与早期宽波另见[起伏出现的实际帧](../experiments/fork/data/v1/figures/emergence.png)。

可以从一小段原材料跟起。材料角 π/4 到 π/3 的内圈段，顶点 ID 为 4056…4064，半径约 .803577；同角度外缘段是 7704…7712，半径为 1。沿加载始终读这些 ID，不能改用变形后的空间极角选点。以 4056 为例，q=.06 的 z 为 −.00653227；到 .12，上排为 +.00891522，下排为 −.00898200。单点高度不代表褶数，却能确认我们跟的是同一块材料，而非每张图里看起来相似的部位。[原高度圈线](../experiments/fork/data/v1/figures/sections.png)把这一观察扩展到完整的内、外两圈；原顶点及全谱在 [index.json](../experiments/fork/data/v1/index.json)，坐标、初态和梯度在 [edge 原档](../experiments/fork/data/v1/runs/edge/history.npz)与 [broad 原档](../experiments/fork/data/v1/runs/broad/history.npz)，面板身份见[图注来源](../experiments/fork/data/v1/figures/provenance.json)。

两排多出的总自然面积在浮点求积精度内相同。这里的 q 定义为 `Σ A⁰_f λ_f² / Σ A⁰_f − 1`：A⁰ 是平片三角面面积，λ 是指定的自然**长度**倍率，λ² 才是面积倍率。q=.12 表示总目标面积比参考面积多 12%，并不表示松弛后的三维实面积恰好多 12%。按档案求积口径，同网格两臂的配对目标面积最大差为 1.78e−15。

圆环内外半径为 .4、1，192×40 网格，固定内圈位置，法向自由。共同前史是 q=0/.04/.06，输入 `λ=exp(g_b ρ³)`，其中 `ρ=(r−.4)/.6`，按材料面质心取值。到 .06 才分叉：上排固定已有 g_b，追加更集中的 `g_e ρ³²`；下排继续增加 g_b。两侧的网格、材料弯曲系数、实际初始扰动和共同前史逐位一致，分叉后各自从上一接受态续算，没有重新播种。因此这次配对可以把后续差异归到**后段生长分布**，而非多给了面积或另换一个起点。

首次非零载荷先松弛平面，再在最低负高度谱簇中以 seed 抽方向，经全能量下降回溯接受小扰动；实际方向和幅度都存档。生长输入只依赖材料半径，没有给定角向波数，后来选中的分支仍受这次扰动影响。

数形状时还要辨认所数的对象。下表的局部峰取原顶点高度的周期极大，绝对显著性（prominence）为 .005，长度单位是初始外半径 1；谱峰则是高度方差最大的 Fourier 分量。

| 保存载荷 | 窄边：内/外局部峰 | 宽带：内/外局部峰 | 窄边：内/外主谱峰 |
|---|---:|---:|---:|
| .06，共同状态 | 4 / 4 | 4 / 4 | 4 / 4 |
| .08 | 4 / 16 | 4 / 4 | 4 / 4 |
| .12 | 4 / 16 | 4 / 4 | 4 / 4 |

外缘已经有十六个显著局部峰，最大谱峰仍然是 k=4。宽波上的高次谐波也能形成真实小峰；要认定新的独立失稳模态，还需要这里没有的非平面谱证据。[完整阈值表](../experiments/fork/RESULTS.md)还说明「何时出现」取决于观察尺度：.005 时首次保存区间为 (.06,.08]，.05 时为 (.08,.10]。这些是保存帧的区间，不能补成精确发生时刻。

## 2. 最早卡在哪里，换模型又解决了多少

首版已经见过粗细共存的线索。[edge 的 p=3/16 对照](../experiments/edge/RESULTS.md)中，同 q=.06、原型 β=1e−5 时，p3 的外缘近纯 k5，占方差 99.9543%；p16 的最大峰虽为 k9，却只占 23.6885%，k7/8/9 的功率相近。把这张混合外缘叫「九个规则花瓣」就丢掉了主要事实。它的材料半径 .70/.85 圈以低频为主，外圈高频增强，支持的是空间上的粗细并存。

当时先遇到两个限制。p16 的材料 e-fold 宽度约 .0364，基础径向间隔却是 .05，生长带只有约一个网格宽；原型 β 又直接惩罚邻面法向差，缺少几何权重，无法保持同一物理材料的跨网格解释。换 seed、细步或加密后，原混合外缘分别偏向 k7、k6、k7。加密臂实际扰动为 .00125，原臂为 .0025；有幅度匹配的小扰动对照也不能消除跨网格的谱簇和材料取样变化。同 g 的 p3/p16 更不等面积：g=.24 时 q 约 .17387/.04039，必须与等 q 实验分开。

新补片模型因此显式引入了另一个弯曲系数 κ。它在材料邻域拟合二次曲面，以法向二阶导数和逐邻距残差计能，并按材料面积及自然长度加权；残差抑制未解析的交替起伏。它保留原拉伸能，原型 β 的定义和旧档案都不改。完整公式与模板满秩条件见 [quadratic-patch-natural-v2](../experiments/ruffle/MODEL.md)。圆环 κ 内部为 3e−5，在外侧归一化材料宽 .2 内平滑降到 .02 倍。这种外缘软化同样是指定输入，不能从输出反推成自然物的材料事实。

这个改变有可检验的收益，也有止步处。[光滑几何标定](../experiments/ruffle/data/v1/calibration.json)中，R=2 圆柱在 144×32/192×40 环网上的弯曲能误差约 −.0147%/−.00857%。紧卷边却远没有同等误差保证：独立小半径圆柱在 h/R=.5 时仍有约 −7.9% 到 −22.9% 的方向、边界偏差。实际主候选的[曲率分辨率记录](../experiments/ruffle/data/v1/curvature-resolution.json)给出材料边方向曲率尺度 χ 的 p95=.219、最大 .372；这是拟合曲率乘边长量级的诊断，不能给每个褶签发误差界。[ruffle 路径对照](../experiments/ruffle/RESULTS.md)也保留了实际扰动减半后从三/九转成近八阶，以及粗网格退成近五波的反例。改善弯曲离散，并没有把非凸选路变成唯一答案。

局部附着还给过一次不同维度的提醒。[attachment 四格](../experiments/attachment/RESULTS.md)在 q=.40、交替连边下，保持固定全宽 .5（F05），仅把指定生长参考分区 G05 换成 G10，同向二次背景便出现；只扩大固定范围而保留 G05 仍为异号背景。然而换成 backward 连边后，q=.40 的四格全部是异号背景。比如 F05-G10 的背景特征值由 (−.560784,−.281283) 变为 (−2.634879,+.987792)。同号只是复杂薄片中的背景候选，不能自行认证「杯形」。这里的 G 是人为参考分区，交叉组不等于实际自由边距离；基部少长还伴随其余区域补偿，未单独分离两者。这项反例限定了机制归因，不能靠选回更像木耳的连边来消除。

本轮的 [attachment_v2 检验](../experiments/attachment_v2/RESULTS.md)接着问：旧同号候选是否依赖原弯曲定义？保留半椭圆 40×8、F05/10×G05/10、w=.08、同 q 的目标面积和共同材料点实际扰动，改用上述补片能量。κ=0.000413788108396746 只由 λ=1、`z=.05x²` 单曲面的弯曲能匹配确定，八组共用；[校准原表](../experiments/attachment_v2/diagnostics/calibration.json)中换方向、连边或网格后新旧能量比就变，故它不是 β 的普遍换算，更不是厚度标定。

[从零加载的四格×两连边](../experiments/attachment_v2/diagnostics/metric-report.json)在实际 q=.40 全部得到异号背景。例如 F05-G10 交替组为 (−1.676745,+1.676864)，backward 为 (−1.495934,+1.787419)；八组均过 1e−7 自由梯度阈值和静态无交检查。这里的正负来自核心刚体对齐后的材料坐标**位移二次拟合**，不是实际主曲率；同号不足以认证杯形，异号也不证明每处都为鞍。末态均超出本实验浅折展示闸，不能把数值合格直接当作可展示曲面。原 SciPy 算法的新能量探针在 q=.05 已力失败，主矩阵改用 `coordinate-block-gn-lbfgs-v3`；所以新旧从零路径的差别还混有求解算法，不能独归能量。

更直接的检验在[同坐标算子表](../experiments/attachment_v2/diagnostics/operator.json)和[跨解再松弛记录](../experiments/attachment_v2/diagnostics/cross-report.json)：拿旧 q=.40 的两个 G10 交替解，固定同一原始坐标、连边、固定点及 λ，仅改能量。F05/F10 的旧自由梯度∞分别为 1.9584e−8、1.8023e−8，新能量下变为 .131394、.153725。再用同一 metric 算法，旧能量保留原驻点，新能量则离开同号背景，分别到 (−2.459057,+1.271540)、(−1.044914,+2.640718)，各自在新能量内下降 .0043117313、.0055220870。这排除了“只是换了初态、λ 或优化器才离开旧解”的解释，直接说明弯曲定义改变了旧解的驻点条件；两种能量的绝对值不能跨定义排序。

跨解也留下多解边界：F05-G10 交替组从零得到 E=.0097306598，旧解初始化可到 E=.0097295263，背景不同；未算非平面 Hessian，不能称为多个已证稳定极小值。连边还改变拟合邻域、膜离散与生长求积，不能把换连边的总差归给弯曲。半步、seed43 和一级加密只检验了有限路径；80×16 加密同时改变材料采样与选路，噪声还有不同材料点复用随机值的相关性。四条加密路径的 20 个非零帧虽过力阈值，静态证书却全为 unknown，不能作为有效粗细曲面对照，也不等于确证自交。这次复核收紧的是旧反例的机制归因，没有给出唯一形态、连续体收敛或加载路径防穿透证明。回到圆环，路径与扰动仍要一起追踪。

第 1 节主例首个非零载荷 .04，实际扰动 RMS=.0025，最低负谱簇 16 维；[较密采样反例](../experiments/fork/COUNTEREXAMPLE.md)则从 .01 起，RMS=.00125、簇 8 维，后来外缘为十二峰。它在 .11 超过 85° 展示倾角余量，.12 局部投影反转而返回 unknown，末两帧排除但原档保留。两套历史不能互补中间帧，也不能把十六/十二峰之差单独归给步长。严格的后段场干预只在各套同源两臂内部成立。

同样，首次非零平面诊断并非临界点。主例 .04 的平面分支已经失稳，首次非零保存帧不能定位失稳载荷。[独立平面探针](../experiments/fork/data/planar-v1/diagnosis.json)在 q=.0009765625 得到正高度曲率下界 4.8304e−8，在 .001015625 找到负方向 Rayleigh=−1.6388e−9，并有[另一链路回算](../experiments/fork/data/planar-v1/verification.json)。这只是指定离散平面分支上的正、负端点，没有证明其间单调或不存在更早重入，也没有检查全空间稳定性。非平面帧仍是 `not_assessed`。

## 3. 把圆环打开，窄边与宽带能走到多深

![扇叶 q=.24：窄边、同面积宽场、换连边；珊瑚色为实际朝下面](../experiments/overfold/data/v3/figures/comparison.png)

先看左、中两片的外缘。窄边已有多处小反折，宽场的总体鞍形更深，却没有同样急的细折。珊瑚色是三角面法向 z<0 的标记；它既可来自局部翻边，也可来自大尺度倾转。观察时把颜色与实际邻面折转一起看，不能只数红片，也不能只比全片高度。

材料域是 θ∈[−2.15,2.15] 的开放扇叶，内半径 .12，外半径随角度从 .88 变到 1.12；96×28 格，2813 点、5376 面。97 个内弧点固定位置，其余自由。生长按到全部自由边的最短**材料距离** d 给定：宽带 `exp(−(d/.28)²)`、窄带 `exp(−(d/.035)²)`，固定基部附近另有 .22 宽的生长淡出。κ 内部为 3e−5，在自由边内 .18 平滑减至 .008 倍。域、边界、场宽和软化均为指定；峰谷位置和三维细折由求解产生。

两臂共享 q=0/.04/.06 的实际前史，之后一臂固定宽场幅值追加窄场，另一臂继续宽场，均到 .24。[输入与加载定义](../experiments/overfold/MODEL.md)以及[八帧窄边序列](../experiments/overfold/data/v3/figures/narrow.png)可回查。两臂同 q 的目标面积相同、实际初始扰动相同，干预后各自续算。窄边从 .16 首次保存到朝下面；.24 的高度跨度 .67446，宽场为 1.03898，而最大邻面法向角分别为 135.66°、27.00°。反折是局部的，尚未形成全外缘连续翻边。

这比早期浅扇叶多了一项关键机制。[frond 的浅折对照](../experiments/frond/RESULTS.md)在 .09 有合格静态投影证书，main 到 .12 虽达力容差，投影却 unknown，深载荷窄带探针也不能取得原证书。unknown 可能只是回折后投影重叠，不等于确证三维自交；但缺证据时不能放行为可用曲面。overfold 从平片重新计算，每个候选在能量求值前先检查当前接受态到候选的**整段直线顶点运动**，共边、共点、非共点面对及面退化都覆盖；未证明就拒绝并缩步。它没有给旧末态倒补一张路径证书。

这里的保护还没有让接触响应出场。硬保护配置 2e−5，路径认证阈值严格高于 4e−5+1e−10，排斥激活距离却只有 3e−5。因此这些实际求值的响应能量和力全为零。窄边路径有三条拒绝记录、换连边有五条，都是「整段未获证明」的候选被挡住，重复请求也分别落盘，不能叫三次或五次碰撞。原[试探记录](../experiments/overfold/data/v3/narrow/trials.jsonl)、[回放凭据](../experiments/overfold/data/v3/narrow/replay.json)与[独立测量](../experiments/overfold/data/v3/narrow/audit.json)承载这一区别。

## 4. 那条最急的折，加密以后还在原地吗

![固定旧急折材料区的原三角面；左 96×28，右 144×42，q=.24](../experiments/refinement/data/v1/comparison/material-detail.png)

这张局部图始终围绕旧急折的材料位置，没有跟着新极值移动。先看右片原来尖折的部位如何分散弯曲，再用[四臂整片图](../experiments/refinement/data/v1/comparison/q-0.24.png)确认细网格的其他位置仍有细褶。局部图取材料半径 .22 的上下文圆盘，它同时容得下两个极值；仅凭这张大圆盘的最大角相近，会漏掉迁移。

| q=.24 | 邻面角 p95 / 全局最大 | 全片朝下参考面积 | 固定材料半窗 h=.12 的外缘读数 |
|---|---:|---:|---:|
| 窄边 96×28 | 33.96° / 135.66° | 2.3510% | .098718 |
| 窄边 144×42 | 26.75° / 135.74° | 1.8774% | .109237 |
| 宽场 96×28 | 5.32° / 27.00° | 1.8763% | .018033 |
| 换连边 96×28 | 38.85° / 121.18° | 2.1723% | .098993 |

全局最大角几乎不变，旧位置半径 .06 内的最大角却从 135.66° 降到 **49.25°**，p95 从 73.12° 降到 38.38°。新 135.74° 极值向内迁了材料距离 .19015。角度邻域按**共享边两面材料质心的平均位置**选取；图的整面按面质心筛选；局部朝下面积比例又以圆盘内选出的参考面积为分母。它们不能混为共享边中点判据或全片面积比例。[readings.json](../experiments/refinement/data/v1/comparison/readings.json)保留了所有定义、面对和材料位置。

表末列沿实际三维外缘折线，以材料弧长布置 1000 个中心、两端各排除 .25。令 `u=p(s)−p(s−h)`、`v=p(s+h)−p(s)`，读数是 `RMS(|(v−u)/2|)`，长度单位仍为材料半径 1；它包括平滑曲率，只用于诊断取点，不用于显示或补帧。在 h=.06/.12/.24 三个固定尺度上，细/旧窄边的比值为 1.225/1.107/.816。短、中尺度起伏没有消失，长尺度减弱；具体每条褶的身份和急折半径尚不能保持。宽场的朝下总面积与细窄边恰好接近，外缘读数却差约六倍，也说明总翻面面积不能代替细褶判断。

144×42 的八级加载均达 2e−8 力阈值，但这只是两种分辨率的有限挑战。细网格在新材料点上重新取样生长和 κ，参考面积增加约 .01870%；同 q 是同相对目标面积，绝对离散面积并非逐位相等。两网格名义扰动 RMS=.00125、seed 相同，实际因降能回溯分别变成 7.8125e−5、3.90625e−5，负谱模态也变了。换连边同样改变模态和离散求积。上述差异同时带有离散与选路混杂，不能算纯离散误差或连续体收敛率。

细网格路径零拒绝、零响应，静态最小非共点面距 .003583178；旧窄边为 .002445649。最近对却从急折附近换成基部近邻，不能据距离变大就说接触改善。按材料顶点最小距离>.15 定义远处，四臂都没有远处面对落入 .008 的搜索范围。[完整结果](../experiments/refinement/RESULTS.md)同时保留了这些边界、实际扰动和路径记录。

## 5. 卷回来之后，排斥何时真的起作用

![自由卷带 skew 从平片到反折；同相机、等 xyz，k 表示自然曲率载荷](../experiments/coil/data/v1/figures/skew-sequence.png)

现在换一个问题：让远处材料真正靠近，软排斥是否抵住继续闭合的趋势。图中 k=10 开始出现活动面对，到 13 已卷成接近的两层。这里图题的 k 是**自然曲率载荷 κ**，与前面的 Fourier 谱峰 k 没有关系。[深卷局部及换连边](../experiments/coil/data/v1/figures/skew-detail-k13.png)用红色标出实际激活面。

这条长 1、宽 .16 的平带采用 `coil-hinge/1`：16×2 格、51 点、64 面，三个非共线点固定，其余 144 个 XYZ 标量自由。面内 λ=1，以材料方向 α 的局部自然二面角偏好驱动卷曲；这是指定自然曲率，未由双层差异生长推导，也没有指定螺旋或目标坐标。它与前面的等面积生长实验共享研究问题和保护/排斥接口，驱动模型另有身份。

先在[同载荷方向对照](../experiments/coil/data/v1/figures/directions-k9.png)看 κ=9：沿长轴偏好 `aligned` 已激活 4 对；正偏转 α=+.45 与负偏转 α=−.35 仍零激活。两者的远处最小间隙分别为 .13055、.036497。继续实算后，正偏转在 κ=11 首次保存到激活，负偏转 `skew` 在 10 激活；两者都到 13。偏转推迟了相遇，现有证据没有持续无接触的自由错开实例。α 同时改变纵向弯曲和扭转相关偏好，不能把作用全归成横向逃逸。

`skew` 的 κ=13 末态有 12 个活动对，实测最小间隙 .01795996，接触能 2.55529e−8、接触力范数 .00101536。活动对的最小材料顶点距离在 .35108… .52498，全部超过另行诊断的「远处」阈值 .30。求解并未只挑远处：所有无共有顶点面对均参与响应。各对的 ID、重心权重、材料位置和 XYZ 可在[原始审计](../experiments/coil/data/v1/skew/audit.json)的 `frames/geometry` 回读。

还有直接的开关检验。在**同一末态坐标**沿归一化自由弹性下降方向，关响应的导数为 −.00101531，开响应的总导数为 +5.54e−8。同一个 1e−6 微步通过路径认证，关闭时弹性能下降 1.015e−9，开启时总能增加 1.50e−11。这是固定载荷的虚拟能量干预，说明排斥抵住了该闭合方向；它没有创造另一个平衡帧。全路径关闭响应但保留保护的 `skew_guard_only` 在 κ=10 尚收敛，11 则在 .002 附近经 196 次拒绝后停机，自由梯度约 7.75e−5；[开关图](../experiments/coil/data/v1/figures/skew-switch-k11.png)保留失败留白。这只能说明本次求解路径未能继续，不能证明不存在其他合法平衡。

这里硬保护间隙为 .002，软排斥激活为 .018，末态实测距离为 .01795996，全路径保守下界约 .00200144。四个量各司其职，均无厚度标定；共有点/边的局部材料仍只获零厚度分离保证。更早的 [contact v2](../experiments/contact/README.md)在受限柱状可展窄片、23 个角度自由度中检验了同一机制，激活距离为 .02；其平衡不能称自由 XYZ 平衡。自由卷带也还没有网格收敛：换连边后 `skew` 末态活动对从 12 变 3，原顶点 RMS 差约 .2500；沿长轴例减半步长的差约 1.89e−6，并不能替它解除连边敏感性。

## 6. 沿证据复查：模型身份、判据与命令

模型版本、求解版本和数据目录版本分开记。下表是回到定义的索引；同一个希腊字母跨行出现时，不继承上一行含义。

| 身份与入口 | 系数或输入含义 | 本轮能据以判断的范围 |
|---|---|---|
| [原型 Sheet](MODEL.md)（档案 folds.history/1），[v1 结果](RESULTS.md)；edge、attachment 延续此能量 | β 为无几何权重邻面法向差系数；g 为累计对数伸长；p 为径向分布指数 | 保留原表及分支反例；β 无厚度、跨网格材料标定 |
| [quadratic-patch-natural-v2](../experiments/ruffle/MODEL.md)：ruffle / fork / frond / overfold / refinement | κ 为补片弯曲系数场；q 为相对目标面积；与原 β 无通用换算 | 光滑标定与力/能量独立核验，不自动覆盖紧卷边；非平面稳定性未评估 |
| [attachment_v2 模型与输入](../experiments/attachment_v2/README.md)、[回读合同](../experiments/attachment_v2/FORMAT.md)；同一 quadratic-patch-natural-v2 | 均匀 κ≈4.13788e−4，来自单曲面能量锚点；F/G 分别控制固定全宽/生长参考分区 | 匹配八格、同坐标换能量与跨解检验；非唯一性和加密静态证书失败均保留 |
| [fork 求解与来源合同](../experiments/fork/README.md)：coordinate-block-gn-lbfgs-v3 | retain_history 是同载荷内度量更新时保留拟牛顿历史；不改变能量 | 原档保存接受迹，深审计核对计数必要边界，未保存的线搜索坐标不能声称已逐次回放 |
| [overfold-safety-display/1](../experiments/overfold/MODEL.md)，当前数据 v3；refinement 数据 v1 | accepted-anchor-patch-lbfgs-v1；swept-bvh-bernstein-interval-v1；路径阈值 >4e−5+1e−10 | 含平面预检、扰动和全部候选；从平片逐事件回放，未知试探拒绝；这组响应零激活。数据 v3 不表示弯曲能 v3 |
| [contact v2 路径定义](../experiments/contact/MODEL.md)及[受限曲率能](../experiments/contact/README.md) | B=.01，κ 为自然曲率，23 个角度自由度；激活 .02 | 受限运动的排斥与连续保护基准，非自由片 |
| [coil-hinge/1](../experiments/coil/MODEL.md)，数据 v1 | D=.0002 为新铰链系数，κ/α 为自然曲率幅度/方向；激活 .018 | 自由 XYZ 路径中真实排斥，但连边敏感；非连续壳收敛模型 |

判据也要对应各自的问题。圆环、扇叶的力展示上限为 1e−7，主路径实际求解阈值 2e−8；coil 自由 XYZ 梯度容差为 2e−7。力达标说明一阶驻点，SciPy success、局部稳定性、可见起伏另报。fork 还要求静态证书、最大面倾角≤85°和邻面角≤45°，这是保守的浅折展示筛选，不能套给深扇叶。这里所有非平面生长/卷带帧均未获完整二阶稳定性证明；早期四个点名帧的[stability 独立研究](../experiments/stability/RESULTS.md)仅对实际被检验坐标有效。

静态证书证明保存的零厚度三角面分离；投影 unknown 不表示已自交，也不提供展示有效性。连续保护检查的是接受锚点之间的算法直线段，有限精度支持域、严格余量和细分预算都属于证书条件；它不等于物理时间中的运动，更没有普适防穿透或真实厚壳承诺。路径下界、实测最近距离、响应激活距离不能互换。能量或力的独立重算、原字节绑定、完整路径回放又各有分工，摘要一致本身不能证明力学正确。

下面的精简复核从仓库根在空闲本地环境执行，使用锁定的 Python 3.12.11。`uv sync` 准备本地环境；随后各审计只读原档，报告写独占临时目录。深审计通常以分钟计，具体取决于机器与负载。编译/新计算需要本机 C11 编译器，出图才需要 plot 依赖。

```sh
set -eu
uv sync --locked
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
round2_check=$(mktemp -d "${TMPDIR:-/tmp}/folds-round2-check.XXXXXXXX")
uv run --locked python -m experiments.fork.audit experiments/fork/data/v1 --out "$round2_check/fork.json"
uv run --locked python -m experiments.overfold.audit experiments/refinement/data/v1/narrow > "$round2_check/refinement.json"
uv run --locked python -m experiments.coil.audit experiments/coil/data/v1/skew > "$round2_check/coil-skew.txt"
```

卷带命令只读比对原审计并打印文本摘要，结构化结果仍在原档 [skew/audit.json](../experiments/coil/data/v1/skew/audit.json)。附着新模型可继续只读复核完整从零/跨解记录（含加密 unknown），以及封存字节：

```sh
uv run --locked python -m experiments.attachment_v2.verify experiments/attachment_v2/metric-data > "$round2_check/attachment-v2-metric.json"
uv run --locked python -m experiments.attachment_v2.verify experiments/attachment_v2/cross-data > "$round2_check/attachment-v2-cross.json"
uv run --locked python -m experiments.attachment_v2.seal > "$round2_check/attachment-v2-seal.json"
```

这些代表链并未替代所有档案审计。首版与 attachment 的完整核验见各自[edge 入口](../experiments/edge/README.md)、[attachment 入口](../experiments/attachment/README.md)；独立平面谱的只读命令见 [fork 入口](../experiments/fork/README.md)。要回读第 1 节同一段材料，可直接运行：

```sh
uv run --locked python - <<'PY'
from folds.history import load
for arm in ('edge', 'broad'):
    a, m = load('experiments/fork/data/v1/runs/' + arm)
    for i in (2, 3, 5):  # 实际 q=.06/.08/.12，帧号从零起
        print(arm, i, a['X'][4056:4065], a['P'][i, 4056:4065])
        print('outer', a['P'][i, 7704:7713])
        print('exit / geometry', m['frames'][i]['solver'], m['frames'][i]['geometry'])
PY
```

从平片新算一对圆环分支则用下面的外层生产入口。`mktemp` 只创建父目录，`--out` 子目录必须尚不存在。下方另列小网格合同试算；它不替代大网格形态证据。原档的 spec、实际结果和失败都不覆盖。

```sh
set -eu
uv sync --locked --extra plot
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
round2_new=$(mktemp -d "${TMPDIR:-/tmp}/folds-round2-new.XXXXXXXX")
uv run --locked python -m experiments.fork.replay --spec experiments/fork/data/v1/spec.json --out "$round2_new/fork" --native-dir "$round2_new/native"
uv run --locked python -m experiments.fork.report "$round2_new/fork"
uv run --locked python -m experiments.fork.audit "$round2_new/fork" --out "$round2_new/fork/verification.json"
uv run --locked --extra plot python -m experiments.fork.figures "$round2_new/fork"
```

小网格只执行到审计为止：出图入口固定使用 192×40 网格索引，还要求 q=.10，不适用于 small-v2，不能接着调用 `figures`。

```sh
set -eu
uv sync --locked
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
round2_small=$(mktemp -d "${TMPDIR:-/tmp}/folds-round2-small.XXXXXXXX")
uv run --locked python -m experiments.fork.replay --spec experiments/fork/data/small-v2/spec.json --out "$round2_small/fork" --native-dir "$round2_small/native"
uv run --locked python -m experiments.fork.report "$round2_small/fork"
uv run --locked python -m experiments.fork.audit "$round2_small/fork" --out "$round2_small/verification.json"
```

下列两条可分别独立执行，仍先沿用上面的环境设置；前者完整加密生产、回放、独立核验并比较，后者重算自由卷带并独立审计。`refinement.study` 最后会生成比较图，因此也显式启用 `--extra plot`。加密归档生产约 17 分钟、回放约 19 分钟，另有核验和比较成本，只是原执行机的实测，不是时限保证。

```sh
round2_fine=$(mktemp -d "${TMPDIR:-/tmp}/folds-round2-fine.XXXXXXXX")
uv run --locked --extra plot python -m experiments.refinement.study --out "$round2_fine/result" --work "$round2_fine/work"
```

```sh
round2_coil=$(mktemp -d "${TMPDIR:-/tmp}/folds-round2-coil.XXXXXXXX")
uv run --locked python -m experiments.coil.recompute experiments/coil/data/v1/skew --out "$round2_coil/skew"
uv run --locked python -m experiments.coil.audit "$round2_coil/skew" --write
```

深扇叶三臂的新算及临时副本回放见 [overfold 的分账命令](../experiments/overfold/README.md)。原档只用普通 audit、seal（不加 `--write`）、report 的 `--verify-display`；`--replay-dir`、`--independent`、普通 report 和重画都会写盘，必须指向新副本或新算目录。新输出保留自己的来源身份，不靠重封旧档消除差异。跨机器、后端或扰动选路不同，应留下差异重新分析。

这条研究线目前能逐项回答的是：在明确匹配的路径上，后段生长位置改变了外缘细尺度；有限网格挑战后细褶仍可见，具体急折却迁移了；受保护的深卷边尚未激活响应，而指定自然曲率的自由卷带确实出现了远处排斥。尚缺的是实物材料标定、厚度、非平面稳定性、连续体收敛与形态唯一性。下一次看到一张相似的自然表面，可以先追踪材料增长分区与边界，再检验它是否对同样的干预给出同样响应。
