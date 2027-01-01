# 万物成形 · 褶皱

同一圈边缘再长一次，褶数会一样吗？给一张平片、一条局部生长规则，为什么会长出没有指定的波峰？这里保留可操作的网页、研究代码和真实计算档案。

## 打开作品

在线入口：[褶皱的诞生](https://folds.wonderloom.space/)，已强制 HTTPS，路径不带 `/folds/` 前缀。根入口进入三幕展览；研究状态直达 `web/` 或 `web/grow/`。主站使用 [作品直达](https://folds.wonderloom.space/?from=wonderloom)，来访者可返回 [Wonderloom 项目](https://wonderloom.space/projects/folds/)，各幕和实验问题可继续阅读对应文章。

`first-edition` 保留首发快照；线上展示的是 main 最近一次成功的 Pages Actions 部署，可能晚于首发，也可能落后于 main 最新提交。旧 GitHub Pages 项目地址继续跳转到新域，去掉 `/folds/` 前缀并保留查询参数和 hash；新分享链接请使用以上正式入口，详见[发布与衔接](docs/DEPLOYMENT.md)。

只需 Python 3 和支持 WebGL 的现代浏览器，无 npm、构建、CDN、登录或在线求解：

```sh
python3 explore.py
# 端口占用或不自动打开浏览器时：
python3 explore.py --no-open --port 0
```

服务仅监听本机 loopback，按终端打印的实际地址访问，Ctrl+C 结束。以下路径使用同一服务：

| 路径 | 内容 |
|---|---|
| `/`、`/web/grow/` | 生长、深折、同一材料区的网格挑战、自由卷带相遇 |
| `/web/` | 首版研究浏览器：圆环、局部附着、集中生长和点名稳定性证据 |
| `/web/story/` | 三幕展览及最终图像、无声视频 |
| `/web/workshop/` | 三幕独立模型、源码与可阅读的复算步骤 |
| `/web/toys/growth.html`、`/web/toys/cortex.html` | 三维薄片生长和二维皮层截面实验台 |
| `/experiments/ruffle/viewer.html` 等 | 各研究实验自身的查看器，见对应 README |

先试 `/web/grow/#scene=overfold&pair=resolution&compare=1&frame=7`，点“看同一处”：旧网格该处最急，细网格该处变圆，别处仍可能急折；它不证明网格收敛。再试 `#scene=fork&compare=1&frame=5&trace=1`，跟踪同一材料段；`#scene=coil&pair=mesh&compare=1&frame=13&contact=1` 查看真实排斥。首版反例入口为 `/web/#view=ring&scenario=seeds&beta=0.00005&seed=19&g=0.18`。

拖动旋转，滚轮或双指缩放。滑杆与重放只选择实算保存帧，节拍不是物理时间；缺帧不插值。原坐标、原三角面和 XYZ 等比例保留。证据面板可回读配置、档案、力、退出原因与复算命令。[网页机制与验收](docs/EXPLORER.md)、[材料区对照](web/grow/RESOLUTION.md)说明显示边界。

## 从问题走到证据

当前研究导览是 [ROUND2](docs/ROUND2.md)：从宽波与细褶、反折与有限网格挑战，走到真正相遇。首版问题在 [RESEARCH](RESEARCH.md)，原表、假平衡与重松弛反例在 [RESULTS](docs/RESULTS.md)，原型定义在 [MODEL](docs/MODEL.md)，数组与 API 在 [CONTRACT](docs/CONTRACT.md)。

| 研究线 | 定义、回放与原档入口 |
|---|---|
| 首版 ring / ear / edge / attachment | [圆环](experiments/ring/README.md)、[局部附着](experiments/ear/README.md)、[集中生长](experiments/edge/README.md)、[附着交叉对照](experiments/attachment/README.md) |
| 点名坐标的二阶证据 | [stability](experiments/stability/README.md)与[跨平台复核](experiments/stability/REPRODUCIBILITY.md) |
| 补片自然弯曲模型 | [ruffle](experiments/ruffle/README.md)、[fork](experiments/fork/README.md)、[frond](experiments/frond/README.md)、[attachment_v2](experiments/attachment_v2/README.md) |
| 深折、逐事件路径与加密 | [overfold](experiments/overfold/README.md)、[refinement](experiments/refinement/README.md) |
| 接触机制 | [受限角度 contact](experiments/contact/README.md)、[自由 XYZ coil](experiments/coil/README.md) |

原型 Sheet 的 β 是无几何权重邻面法向差系数；新模型 `quadratic-patch-natural-v2` 的 κ 不与 β 通用换算；`coil-hinge/1` 用 λ=1 与指定自然曲率。模型、求解器、数据目录版本分别记账。低力残差、SciPy success、可见起伏与稳定性不是同一个结论。静态无交只覆盖保存的零厚度表面；路径证书只覆盖约定的算法段，不等于物理动力学。非平面稳定性、厚度标定、连续体网格收敛、唯一形态和实物定量拟合均无普适结论。

## 研究环境与命令

网页运行无需科学依赖。研究使用 Python 3.12.11、uv 与原样保留的 `uv.lock`。从仓库根执行：

```sh
uv sync --locked --extra plot
uv run --locked folds --help
uv run --locked folds inspect data/results/v1/diagnosis/restart-0.0002-0.03

# 轻量启动检查
uv run --locked pytest -q tests/test_explore.py
```

完整研究与浏览器验证由维护者在独立验证环境运行；本机只做轻量抽查，不将未执行项称为通过。完整命令如下，绘图依赖不可省略：

```sh
uv run --locked --extra plot pytest -q tests experiments
node web/check-data.mjs
node web/check-target.mjs
node web/check-browser.mjs --out outputs/browser
node web/grow/check-browser.mjs --out outputs/grow-browser
```

Node 22+ 和本机 Chrome / Chromium 仅用于开发验证，非网页运行前提。浏览器脚本使用自己的空闲端口、临时 profile 和进程，可用 `--browser` 指定浏览器。完整科学审计、重算和批量出图按实验 README 与 [ROUND2 的分账命令](docs/ROUND2.md#6-沿证据复查模型身份判据与命令)执行。

Linux 已知边界：Node 22、Python 3.12.11 和锁定的 plot 环境下，旧研究套件仍有 17 项原有跨平台逐位检查失败（attachment 7、ear 7、ring 1、回归 2）；其中 12 项注入被提前拒绝。失败项及错误与基线逐条一致，不代表全套通过；未调宽检查或改写封存数据。详见[公开核验边界](docs/PUBLIC_SNAPSHOT.md#验证与复核)。

首版新算示例：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked folds baseline --out outputs/legacy-new
uv run --locked folds compare --legacy outputs/legacy-new --out outputs/comparison-new.json
uv run --locked --extra plot folds plot data/results/v1 --out outputs/figures-new
```

原档只读；新算、回放、重画与诊断必须写新目录。`data/results/v1/` 保留首版 116 帧，各 `experiments/` 下保留独立版本的真实 `history.npz`、输入、配置、失败、图表、派生显示与来源凭据。只读核验也需依实验版本选入口，勿把首版 CLI 套给新模型。

## 公开快照与文章

[公开材料清单](docs/PUBLIC_SNAPSHOT.md)说明选择、排除、元数据、授权核对、原字节一致性与未验证边界；[机器可读清单](docs/public-snapshot.json)列出逐文件 SHA-256 和来源状态。包字节清单不代表新的科学审计通过，原数值凭据保留自己的版本。

系列文章正文、文章图和文章脚本由 [folds-notes](https://github.com/LoveDaisy/folds-notes)维护，阅读入口为 [Wonderloom · folds](https://wonderloom.space/writing/folds/)。本仓 `docs/series/` 只留指引；[三幕工坊](studio/README.md)提供模型、源码及新目录复算入口；[独立发布与衔接](docs/DEPLOYMENT.md)说明静态白名单、Pages Actions、新域路径、旧址兼容和文章状态链接。本快照不授予新的许可证，不含原始大网格、渲染中间帧、机器过程记录或 git 历史。
