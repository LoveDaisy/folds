# 在同一处比较两张网格

运行 `python3 explore.py --no-open --port 0`，复制打印的作品入口，再追加以下片段即可复现；无需父仓、scratchpad、网络、构建或 npm。

- 首访全片：`/web/grow/`，overfold/narrow +24%，az=-2.15、el=.44。
- 两网格：`#scene=overfold&pair=resolution&compare=1&frame=7`。挑战下拉可发现“加密网格”；条件下拉可单独看96×28或144×42。
- 点击“看同一处”，共同机位 az=2.1、el=.30。拖动旋转、滚轮/双指缩放；“复位视角”或 Home 返回全片。局部框和镜头都写入链接，复制或刷新可恢复。
- 从平片重放或滑杆只选原八个实算帧，q=0/.04/.06/.09/.12/.16/.20/.24。单/双槽及输入切换保持主动局部框；切换挑战清除局部框。播放不重新取景。

固定材料标记在形态模式为暖金面，在“叠看生长场”和“平片上的生长场”中为青蓝疏纹，纹间保留灰→暖金的实际 λ 底色；疏纹沿用曲面光照与深度测试，只表示材料区域，不表示生长值或材料方向。标记固定在旧网格 +24% 最急面对4798/4799的两面材料质心平均位置 `(-.5676728540189356, .9117233056793821)`，材料半径 `.06`。每张网格按自身三角面的**材料面质心**选中并标色整面，边缘呈三角面离散，且保留真实深度遮挡。角度则按两相邻面**材料质心的平均位置**到中心的距离 `<.06` 选取，以本帧实际三维面法向计算。这不是共享边中点。局部与全片最大角逐帧导出、逐槽回读。

末帧局部最大角135.66413° / 49.24954°，全片135.66413° / 135.74111°；两个末帧全局极值的材料距离 .19014553。原处在细网格上变圆，别处仍有急折。标色和局部读数都不跟随新极值。共同近景框由两网格全部八帧中所选整面顶点及各自末帧全局极值面对的顶点生成，包含平片；既不预取八帧来取景，也不随帧改变中心、比例。用户主动缩放后可裁掉上下文。

同 q 是相同相对目标面积。参考面积2.128643574 / 2.129041570略异；连续生长场在各自离散材料点重采样，实际扰动RMS为7.8125e-5 / 3.90625e-5，选路也有别。面数不是褶数，本例不证明唯一性、网格收敛或追踪到同一条褶移动。两路径全程数值防穿透，排斥零激活，区别于卷带实际响应；证书不是物理动力学或真实厚度接触证明。非平面稳定性未评估。

原档只读：`experiments/overfold/data/v3/narrow` 与 `experiments/refinement/data/v1/narrow`。新显示包沿用 overfold 场景，细网格 case 名为 `refined`，来源链接仍指原 refinement 档案。`source-pins.json` 固定七份原始档案/路径凭据；导出调用原 `experiments.overfold.audit.check`，核对回放和现有审计证据，再导出原始 binary64 XYZ/λ。独立检查重算全部坐标、实际输入、力/能量/退出、路径与几何读数，并独立重建共边邻接核对局部身份。

当前显示包共12条件、104帧、135文件（13,307,617字节）。公开快照保留当前数据、原始科学档案、固定来源与检查源码，排除浏览器调试截图、执行日志及过程说明。它们不是运行依赖；公开清单不继承原执行报告的通过状态。

以下完整复查在独立验证环境执行，选择全新输出目录，不能覆盖原档。普通检查不依赖任何 git 历史对象：

```sh
uv sync --locked
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python web/grow/export.py --out /tmp/folds-resolution-data
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -O web/grow/check_data.py --data /tmp/folds-resolution-data --negative --scratch /tmp --report /tmp/folds-resolution-data-check.json
node web/grow/check-browser.mjs --out /tmp/folds-resolution-browser
```

浏览器检查使用真实本机 Chrome + SwiftShader、CDP设备尺寸/触控仿真，不代表实体手机或硬件GPU。测试截获实际 WebGL bufferData、uniform、viewport、drawArrays，独立NPZ oracle决定期望身份；负例重签派生包摘要，仍应由语义检查拒绝。DPR1.25/2各自 go 后开启投影序列，并各自注入单帧7px偏移验证拒绝。360px控件按完整矩形核对，不靠 overflow 裁切。美感不由数字或测试裁定。
