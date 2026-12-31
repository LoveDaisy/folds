# 独立静态发布与站点衔接

本仓是 LoveDaisy/folds 的独立检出。首发版本为 `first-edition`，在线入口为[《褶皱的诞生》](https://lovedaisy.github.io/folds/)，本地研究入口由 `explore.py` 指向 grow。自定义域名尚未启用；发布和域名配置由维护者管理，构建产物不授予新许可。

## 构建与 Pages

```sh
# Python 3.12 标准库即可；不需要 uv、git 历史、npm 或外网。
python3 tools/build_site.py --out outputs/site
python3 tools/check_site.py outputs/site
node tools/check_site_browser.mjs --site outputs/site --out outputs/publication-smoke
python3 -m http.server 8000 --bind 127.0.0.1 --directory outputs/site
```

输出目录须不存在或为空，工具不删除旧产物。`tools/site-files.json` 是发布文件的唯一白名单：应用、最终媒体、保存的显示包、页面引用的科学原档与说明。研究页跨层 import、逐帧输入、完整梯度、失败和 grow 原档回链因此可独立读取。Markdown 与求解源码作为原文件供读取/下载，不在发布时求解或改写。仅为旧 ear 的 `figures/` 目录链接生成一个图版索引；没有生成或修改科学结果。

不发布整个 checkout：工作流、发布测试、构建工具、环境、过程台账与未被网页引用的研究材料不进入站点。公开包字节清单随材料说明供回读，不代表科学审计。归档查看器逐项核对摘要的原始校验源码作为静态字节保留，不在发布时执行。发布包约 245 MB，主要是保留证据回链所需的科学档案；媒体、网格及档案均取本仓现有字节。没有 CDN、外站资源借用、CNAME、服务工作线程或远程运行依赖。新增资源时须显式更新白名单及公开文件清单，再检查链接；未列文件不会被悄悄上传。

`.github/workflows/pages.yml` 对 PR 构建并检查相同产物，部署 job 明确排除 PR。只有 main 的 push，或在 main 手动触发，才进入 `github-pages` 环境并使用 Pages/OIDC 写权限；其他 job 只有 contents read。维护者需在仓库 Settings → Pages 将 Source 设为 GitHub Actions，并按需要设置环境保护。正式入口使用 `https://lovedaisy.github.io/folds/`。相对路径产物也能在根路径挂载作本地检查；这不表示另一个域名已经配置。

根 `index.html` 以相对地址跳转到 `web/story/`，完整保留 query 和 hash，使用 replace 避免“返回”陷入入口循环。禁用 JS 时有明确展览链接；自动携带参数需要 JS。站内链接、模块和 iframe 都从当前目录解析，不使用 `/web/` 根绝对地址。研究 hash 直达 `web/`，第二轮 hash 直达 `web/grow/`，不要把两种状态串误发到展览根。

## Wonderloom、作者仓与三幕工坊

沿用 Cerulea / Umbrelume 的来访约定：`?from=wonderloom` 显示返回 `https://wonderloom.space/projects/folds/` 的链接。标记沿本作品 HTML 导航与内嵌实验台传递，不用 referrer、存储或任意 return URL。独立访问时不显示项目回链；系列阅读与章节回链始终可用。

主站项目入口使用 [作品直达](https://lovedaisy.github.io/folds/?from=wonderloom)。下表保留文章原稿中的实际状态串，统一在 `https://lovedaisy.github.io/folds` 后拼接路径，不改 hash。文章中的 `/web/...` 与 `../../web/story/media/...` 应解析到该项目路径，避免落在主站自己的 `/web/` 下。

| 原稿章节 | 本作品直达（项目路径前缀之后） | 返回原稿的章节 |
|---|---|---|
| 第一篇：开场、木耳、核桃、大脑 | `/web/story/?from=wonderloom` | `folds-1/#4-多出来的那一截`、`#2-剥核桃`、`#3-给大脑做个模子` |
| 第二篇：数波浪，原型平片 | `/web/?from=wonderloom#view=ring&scenario=flat&beta=0.0002&g=0.03` | `folds-2/#3-数波浪` |
| 第二篇：换种子重长 | `/web/?from=wonderloom#view=ring&scenario=seeds&beta=0.00005&seed=19&g=0.18` | `folds-2/#3-数波浪` |
| 第二篇：大波上长小波 | `/web/grow/?from=wonderloom#scene=fork&compare=1&frame=5&trace=1` | `folds-2/#4-花边有多宽` |
| 第二篇：皮层厚度 | `/web/toys/cortex.html?from=wonderloom` | `folds-2/#5-再开一条脑沟` |
| 第三篇：自己长一片 | `/web/toys/growth.html?from=wonderloom` | `folds-3/#3-拍木耳` |
| 第三篇：找同一条折痕 | `/web/grow/?from=wonderloom#scene=overfold&pair=resolution&compare=1&frame=7` | `folds-3/#4-找一条折痕` |
| 第四篇：一块布有多大、切开大脑 | `/web/story/#lenses`，`/web/story/media/stage3/brain-cutaway.webp` | `folds-4/#3-一块布有多大`、`#4-把大脑切成小方块` |

原稿阅读前缀为 `https://wonderloom.space/writing/articles/`，系列目录为 `https://wonderloom.space/writing/folds/`。章节与状态语义按四篇原稿核对，锚点按主站使用的 heading slug 规则核对。线上文章可达性与主站文章导入后的绝对 URL 改写仍须由主站维护者验收，不能据本地作品检查声称它们已发布。

三幕中的求解和视觉处理见 [studio](../studio/README.md)；文章正文、配图和文章脚本归 [folds-notes](https://github.com/LoveDaisy/folds-notes)。本仓保留作品与机制来源，不复制文章、外部照片或作者仓过程材料。工坊配方产生新结果，不保证逐帧复现成片。原型 β、补片 κ、coil 与三幕模型的身份和科学边界继续分别报告。

## 有限验证

轻量静态检查扫描发布文件边界、HTML/模块/样式/文档的字面引用和 grow 的来源路径。真实浏览器抽查须对该产物分别挂在 `/` 与 `/folds/`，检查入口参数、iframe、两实验台、文章中的指定状态、媒体与证据回链，并检查 390×844 卷带两种挑战、两臂、单图/对照、有无来访标记的末帧首屏操作与回链，另抽查 320/360px 和桌面及 overfold/fork 文章直达。测量和截图保存在 `--out` 目录。该检查不替代完整浏览器/GPU 套件或科学复算。完整命令仍见 [README](../README.md)。Linux 的旧研究检查已知失败与基线逐条一致（17 项，其中 12 项注入提前拒绝），详见[核验边界](PUBLIC_SNAPSHOT.md#验证与复核)；静态站点检查不能替代研究套件，也不表示全套通过。
