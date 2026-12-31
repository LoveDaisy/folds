# 三幕工坊：从规则到影像

这里收录三幕展览的六份独立求解与渲染源码，以及可打印、可执行的复算入口。输入几何由代码生成，不需要下载网格、照片或纹理。先读 [模型与边界](MODELS.md)，再按 [复算说明](REPRODUCE.md) 建立自己的输出目录。

看最终作品：[三幕展览](../web/story/)。读机制的来龙去脉：[Wonderloom 系列](https://wonderloom.space/writing/folds/)；文章正文、配图及文章脚本由 [folds-notes](https://github.com/LoveDaisy/folds-notes)维护。[发布与衔接](../docs/DEPLOYMENT.md)把展览、实时实验台、研究回放与文章原稿分清；静态发布不调用本工坊求解或渲染。

| 幕 | 求解器 | 渲染器 | 输入条件 |
|---|---|---|---|
| 放任自由：绣球菌、木耳、自排斥对照 | [diff_growth.cpp](src/diff_growth.cpp) | [render_specimen.py](src/render_specimen.py) | 内置薄片种子、生长场、附着点、随机种子 |
| 关进腔室：核桃仁 | [walnut_growth.cpp](src/walnut_growth.cpp) | [render_walnut.py](src/render_walnut.py) | 内置双瓣薄片、解析腔室与隔板、增厚日程 |
| 软核与膨胀外层：脑沟回 | [brain_fem.cu](src/brain_fem.cu) | [render_brain.py](src/render_brain.py) | 内置光滑体、BCC 四面体网格、皮层生长张量 |

```sh
# 在仓库根目录运行；默认只打印命令，不计算、不写盘。
python3 studio/run.py solve sparassis --out outputs/studio-new
python3 studio/run.py solve walnut --out outputs/studio-new
python3 studio/run.py solve brain --out outputs/studio-new
```

[recipes.json](recipes.json) 只记录选用的预设和覆盖值；其余数值以源码的 `Params` / `get_preset_params` / `Config` 为准。[来源与可验证范围](PROVENANCE.md) 区分了原件身份、已有生产统计和本次轻量检查。

这是机制与影像的复算入口。完整生产调用、相机调整和编码时间线没有全部留存，因此配方用于产生新结果，不能保证复现展览的每一帧。原始大网格、渲染中间帧、环境缓存与内部记录不在此目录。三份 `*series*` 文章制图稿归文章仓；本目录也不授予新的许可。
