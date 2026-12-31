# 独立静态发布与站点衔接

本仓是 LoveDaisy/folds 的独立检出。在线入口为[《褶皱的诞生》](https://folds.wonderloom.space/)，自定义域名已启用并强制 HTTPS，站点挂在域名根路径，不带 `/folds/` 前缀。本地研究入口仍由 `explore.py` 指向 grow。发布和域名配置由维护者管理，构建产物不授予新许可。

`first-edition` 是固定的首发标签，不随发布移动。线上版本取决于 main 最近一次成功的 Pages Actions 部署，不由该标签决定，也不保证等于 main 最新提交；构建或部署失败时，线上仍保留上一次成功发布的产物。

## 构建与 Pages

```sh
# 正式构建使用 Python 3.12 和固定展示图编码器；无需 git 历史或 npm。
python3 -m pip install --only-binary=:all: Pillow==13.0.0
# 研究环境 uv sync --locked --extra plot 已包含同版本 Pillow。
python3 tools/build_site.py --out outputs/site
python3 tools/check_site.py outputs/site
node tools/check_site_browser.mjs --site outputs/site --out outputs/publication-smoke
python3 -m http.server 8000 --bind 127.0.0.1 --directory outputs/site
```

输出目录须不存在或为空，工具不删除旧产物。`tools/site-files.json` 是发布文件的唯一白名单：应用、最终媒体、保存的显示包、页面引用的科学原档与说明。研究页跨层 import、逐帧输入、完整梯度、失败和 grow 原档回链因此可独立读取。Markdown 与求解源码作为原文件供读取/下载，不在发布时求解或改写。为旧 ear 的 `figures/` 目录链接生成图版索引，并从 17 张展览原图自动生成去重的多宽度 WebP 展示图；没有生成或修改科学结果。

不发布整个 checkout：工作流、发布测试、构建工具、环境、过程台账与未被网页引用的研究材料不进入站点。公开包字节清单随材料说明供回读，不代表科学审计。归档查看器逐项核对摘要的原始校验源码作为静态字节保留，不在发布时执行。发布包约 250 MB，主要是保留证据回链所需的科学档案；媒体、网格及档案均取本仓现有字节。没有 CDN、外站资源借用、服务工作线程或远程运行依赖。自定义域名由 Pages 设置管理，Actions 构建产物不含 `CNAME` 文件。新增资源时须显式更新白名单及公开文件清单，再检查链接；未列文件不会被悄悄上传。

Pages Source 使用 GitHub Actions 模式。`.github/workflows/pages.yml` 对 PR 构建并检查相同产物，部署 job 明确排除 PR。只有 main 的 push，或在 main 手动触发，才进入 `github-pages` 环境并使用 Pages/OIDC 写权限；其他 job 只有 contents read。安装步骤固定为 `python3 -m pip install --only-binary=:all: Pillow==13.0.0`，在 YAML 中将完整 `run` 命令加引号，以保留冒号并按原命令执行；随后执行正式构建与产物检查。维护者在仓库 Settings → Pages 管理 Source、自定义域名与 HTTPS，并按需要设置环境保护。

正式基址为 `https://folds.wonderloom.space/`。旧址 `https://lovedaisy.github.io/folds/` 仅作兼容入口：跳转到新域并去掉旧项目路径前缀，保留后续路径、查询参数和 hash。例如旧 `/folds/web/grow/?from=wonderloom#scene=fork&compare=1&frame=5&trace=1` 对应新域的 `/web/grow/?from=wonderloom#scene=fork&compare=1&frame=5&trace=1`；查看器加载后可能将 hash 规范化为完整状态串。新链接直接使用正式基址。相对路径产物仍兼容 `/folds/` 子路径挂载，本地启动规则不变。

根 `index.html` 以相对地址跳转到 `web/story/`，完整保留 query 和 hash，使用 replace 避免“返回”陷入入口循环。禁用 JS 时有明确展览链接；自动携带参数需要 JS。站内链接、模块和 iframe 都从当前目录解析，不使用 `/web/` 根绝对地址。研究 hash 直达 `web/`，第二轮 hash 直达 `web/grow/`，不要把两种状态串误发到展览根。

## Wonderloom、作者仓与三幕工坊

沿用 Cerulea / Umbrelume 的来访约定：`?from=wonderloom` 显示返回 `https://wonderloom.space/projects/folds/` 的链接。标记沿本作品 HTML 导航与内嵌实验台传递，不用 referrer、存储或任意 return URL。独立访问时不显示项目回链；系列阅读与章节回链始终可用。

主站项目入口使用 [作品直达](https://folds.wonderloom.space/?from=wonderloom)。主站与作者仓的衔接修改均已合入。下表保留文章原稿中的实际状态串，统一在 `https://folds.wonderloom.space` 后拼接路径，保留 query 与 hash。文章中的 `/web/...` 与 `../../web/story/media/...` 应解析到该作品域名根路径，避免落在主站自己的 `/web/` 下或多加 `/folds/` 前缀。

| 原稿章节 | 本作品直达（作品域名之后） | 返回原稿的章节 |
|---|---|---|
| 第一篇：开场、木耳、核桃、大脑 | `/web/story/?from=wonderloom` | `folds-1/#4-多出来的那一截`、`#2-剥核桃`、`#3-给大脑做个模子` |
| 第二篇：数波浪，原型平片 | `/web/?from=wonderloom#view=ring&scenario=flat&beta=0.0002&g=0.03` | `folds-2/#3-数波浪` |
| 第二篇：换种子重长 | `/web/?from=wonderloom#view=ring&scenario=seeds&beta=0.00005&seed=19&g=0.18` | `folds-2/#3-数波浪` |
| 第二篇：大波上长小波 | `/web/grow/?from=wonderloom#scene=fork&compare=1&frame=5&trace=1` | `folds-2/#4-花边有多宽` |
| 第二篇：皮层厚度 | `/web/toys/cortex.html?from=wonderloom` | `folds-2/#5-再开一条脑沟` |
| 第三篇：自己长一片 | `/web/toys/growth.html?from=wonderloom` | `folds-3/#3-拍木耳` |
| 第三篇：找同一条折痕 | `/web/grow/?from=wonderloom#scene=overfold&pair=resolution&compare=1&frame=7` | `folds-3/#4-找一条折痕` |
| 第四篇：一块布有多大、切开大脑 | `/web/story/#lenses`，`/web/story/media/stage3/brain-cutaway.webp` | `folds-4/#3-一块布有多大`、`#4-把大脑切成小方块` |

四篇文章已在主站发布，阅读前缀为 `https://wonderloom.space/writing/articles/`，系列目录为 `https://wonderloom.space/writing/folds/`。章节与状态语义按四篇原稿核对，锚点按主站使用的 heading slug 规则核对。后续更新仍需分别验收主站文章链接与本作品部署；本地构建检查不能替代线上验收。

三幕中的求解和视觉处理见 [studio](../studio/README.md)；文章正文、配图和文章脚本归 [folds-notes](https://github.com/LoveDaisy/folds-notes)。本仓保留作品与机制来源，不复制文章、外部照片或作者仓过程材料。工坊配方产生新结果，不保证逐帧复现成片。原型 β、补片 κ、coil 与三幕模型的身份和科学边界继续分别报告。

## 有限验证

轻量静态检查扫描发布文件边界、HTML/模块/样式/文档的字面引用和 grow 的来源路径。真实浏览器抽查须对该产物分别挂在 `/` 与 `/folds/`，检查入口参数、iframe、两实验台、文章中的指定状态、媒体与证据回链，并检查 390×844 卷带两种挑战、两臂、单图/对照、有无来访标记的末帧首屏操作与回链，另抽查 320/360px 和桌面及 overfold/fork 文章直达。测量和截图保存在 `--out` 目录。该检查不替代完整浏览器/GPU 套件或科学复算。完整命令仍见 [README](../README.md)。Linux 的旧研究检查已知失败与基线逐条一致（17 项，其中 12 项注入提前拒绝），详见[核验边界](PUBLIC_SNAPSHOT.md#验证与复核)；静态站点检查不能替代研究套件，也不表示全套通过。

展览展示图由 `tools/site-files.json` 的固定来源、尺寸及宽度列表限定，只写入输出目录的 `web/story/media/display/`，不提交生成物。Pillow 13.0.0 使用 Lanczos 全幅缩小、WebP quality=90 / method=6，保留 ICC，不裁剪、不升采样；原件链接及 17 张 WebP、4 段 MP4 字节保持不变。不同用途共享同一来源的候选文件，`srcset/sizes` 对应 CSS 栅格、手机宽度和 DPR。`check_site.py` 同时检查精确生成文件集、解码尺寸、颜色配置、源摘要、生成字节摘要和响应式 HTML；缺失或错误图片会拒绝发布。相同 Python/Pillow wheel 环境下可重复构建并逐字节比较；跨平台编码器的产物仍需独立核对，不声称跨版本逐位一致。

本地 `python3 explore.py` 仍无需依赖或构建：接近展品时使用原图，禁用 JavaScript 时按原顺序显示所有视角。正式页面用展示图阅读，通过各展品的「高清原图」查看当前视角；开场的核桃仁和大脑名称也链接到对应俯视原图。默认视角到近视口才加载，隐藏视角在接近展品且有指针/键盘意图时预取，解码完成后才切换，快速切换保留最后一次选择。视频封面靠近视频才选择展示图；片源和原生播放控件仍保留。

针对展览的独立轻量抽查（冷缓存 390@3、1440@1，双部署基址，含无 JS 与降动效）可运行：

```sh
node tools/check_story_browser.mjs --site outputs/site --out outputs/story-smoke
```

该抽查记录首次静图请求/字节、开场图片矩形、滚动/切换及原图对应、封面和播放/拖动、深链与相对路径；不运行完整浏览器或科学套件。自动播放按浏览器默认策略记录实际状态，可能要求点击；手动播放、拖动和降动效暂停必须通过。此轻量媒体探针主动阻止实验台 iframe 启动实时求解，并在报告中列出排除请求；实验台文件和链接仍经静态／启动检查，运行功能由单独的实验台验收覆盖。
