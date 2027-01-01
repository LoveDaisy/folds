# 网页入口、数据与验收

运行 `python3 explore.py --no-open --port 0`，按打印的实际地址打开 `/web/grow/`、早期薄片研究 `/web/`、展览 `/web/story/`、工坊 `/web/workshop/` 或实时实验台 `/web/toys/`。服务仅监听 loopback，无构建、npm、外网或科学计算包依赖。各实验还有独立 viewer，见各自 README。

静态站点的根入口进入三幕展览，保留查询参数与章节；本地 `explore.py` 仍沿用薄片与卷带回放为默认入口。展览的工坊链接进入可阅读的 HTML，各幕可查看模型与打印复算命令；完整技术原文和源码继续提供。实时玩具保留 `#canvas` 深链，画布旁可返回同一幕并阅读对应文章。

## 实际数据与显示合同

当前 grow 显示包包含 12 条件、104 帧、135 文件；材料区与局部读数见 [RESOLUTION](../web/grow/RESOLUTION.md)。首版浏览器读取 ring / ear / attachment / edge / stability 的原证据，与新模型分账。现有 hash 深链接、各子实验路径和网页内导航保留；研究目录默认收起，展开后可按实验或问题进入，四波/三波、近乎平坦停机与稳定性复核均保留。

浏览器读取真实材料 X、原三角面 F 和已保存 XYZ，三个方向使用相同比例。滑杆和重放切换实际帧，不插动画或在线求解。缺帧留空，错误可重试；未达展示资格的诊断帧不能伪装有效平衡。

`web/model.mjs`、`evidence.mjs` 和 `target.mjs` 分别管理数据、证据与材料目标；`web/grow/data.mjs` 和 `growth.mjs` 管理新版数据与输入读数。加载开始清空旧画面，槽位意图先于异步请求，迟到响应不得替换新场景。真实上传、绘制回执、材料身份与 URL 就绪分别对账。

共享相机、材料点和选定帧记录在 URL 中，可复制或刷新恢复。重放节拍不是物理时间，画面不认证收敛、稳定性或厚度接触。二维实验台和三幕展览中的其他模型不继承薄片研究的数值证书。

## 开发检查

轻量启动检查为：

```sh
uv sync --locked
uv run --locked pytest -q tests/test_explore.py
```

完整验证在独立验证环境执行，本次本机材料整理不运行全套，也不借原报告声明本版本通过：

```sh
uv sync --locked --extra plot
uv run --locked --extra plot pytest -q tests experiments
node web/check-data.mjs
node web/check-target.mjs
node web/check-browser.mjs --out outputs/browser
node web/grow/check-browser.mjs --out outputs/grow-browser
```

Node22+，Chrome / Chromium，可用 `--browser` 指定。脚本使用自己的空闲端口和临时 profile，阻止外网请求并保存结果，退出关闭自己的进程。检查覆盖实际请求、保存帧、相机、控件、URL、GPU 上传与材料身份；独立 NPZ oracle 与派生数据摘要各司其职。派生包重新签摘要仍应被语义负例拒绝。headless / SwiftShader 和 CDP 移动视口仿真不等于真机或硬件 GPU 实测；审美由人判断。

原执行调试截图、机器日志、历史评审和进程快照已排除，它们不是网页依赖。[公开清单](PUBLIC_SNAPSHOT.md)记录保留材料和核验边界。研究档案中的数值图、实验图表、源/修正坐标、路径凭据与科学校验合同继续保留；这些历史凭据不充当公开快照的新执行记录。
