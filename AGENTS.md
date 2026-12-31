# folds 维护约定

从 [README](README.md)进入网页与研究，从 [ROUND2](docs/ROUND2.md)进入当前模型，从 [公开快照边界](docs/PUBLIC_SNAPSHOT.md)了解材料来源。本仓可独立使用，不依赖父目录、私有笔记、过程台账或其他仓库。

## 封存与科学边界

- 原型 Sheet 能量以 `src/folds/energy.py` 为唯一实现。第二轮补片模型与 coil 各有独立身份，不能把旧 β、静态证书或点名稳定性结论迁移到新模型。
- `data/reference/`、`data/results/v1/` 与各实验版本目录是封存证据。不得覆盖、修补或为取得通过重签旧科学档案。新算、新回放、独立诊断与重画必须使用新目录；只读复核按实验明确入口执行。
- 保留真实 X/F、三维全历程、逐面输入、完整梯度、能量、退出原因、失败与反例。网页只读保存帧，不补造缺样、不放大高度，XYZ 同尺度。
- 分别报告指定输入、求解结构、渲染处理与实物观察。低 RMS 不报可见褶数；力容差与二阶稳定性分开；未计算非平面 Hessian 时稳定性为未评估。
- 静态无交仅针对保存的零厚度面；unknown 不等于自交，也不是展示资格证明。深折的数值路径保护、coil 的自由 XYZ 排斥与早期 contact 的受限自由度分别报告。算法路径不是物理时间，保护间隙、实测距离、激活距离和物理厚度不能互换。
- 不声称普适接触已解决、真实时间动力学、实物定量拟合、唯一形态或连续体网格收敛。各实验保留独立合同、测试与数据，不把现状理解成只有 ring / ear。

## 开发与验证

- 启动：`python3 explore.py --no-open --port 0`，只监听 loopback。研究环境：`uv sync --locked --extra plot`，不得改 `uv.lock` 或跳过绘图测试取得通过。
- 轻量启动测试：`uv run --locked pytest -q tests/test_explore.py`。完整科学套件：`uv run --locked --extra plot pytest -q tests experiments`。
- 当前整理任务及独立评审在本机只做轻量验收，不启动全量 pytest、长时审计、完整浏览器套件或批量渲染。全量验证由 Owner 在独立远端环境执行；未跑项必须明确保留为未验证。
- 网页完整检查：`node web/check-data.mjs`、`node web/check-target.mjs`、`node web/check-browser.mjs --out outputs/browser`、`node web/grow/check-browser.mjs --out outputs/grow-browser`。浏览器需要 Node22+ 与 Chrome / Chromium；运行作品无需它们。
- 修改当前包元数据不能改写原科学凭据。公开版仅在 fork / attachment_v2 包校验中逐项排除固定摘要的过程材料；不允许路径通配排除、扩展到科学输入或借新包清单认可旧数值变化。原篡改拒绝断言保留。
- 文档或包元数据变更后，重建当前包字节绑定和公开文件清单；它们仅验证字节，不签发物理正确性。保留各数值凭据所绑定的非执行源码快照。
- 不提交环境、缓存、绝对机器路径、个人/服务器信息、过程日志、原始大网格或渲染中间帧。文章正文/图/脚本归 `folds-notes`；`docs/series/` 只留指引。网站互链、部署工作流与 studio 不属于本轮范围。
