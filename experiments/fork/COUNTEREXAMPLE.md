# 较密采样：清楚差异与反折反例

这是一条从平片实算的独立历史，不是主例的补帧。共同载荷 0,.01,.02,.03,.04,.05,.06；同一接受状态后两侧以 .01 续算到 .12。更早起伏的实际帧留在这里，不能接到主例的 .04 首次扰动之前。原始文件已按固定身份恢复并重新核验；原始档案与逐步谱在 `data/dense-step/`，查看器选择“较密采样”。

窄带分支在 q=.08 出现内四峰、外十二峰；宽带对照末帧仍是四峰。q=.10 仍有单射投影证书，面倾角约77.59°；q=.11 超过统一85°展示余量；q=.12 出现局部投影反转（最大面倾角92.309°），静态投影结论是 unknown。unknown 不是已证实三维自交，但本实验没有路径防穿透与接触响应，故末两帧不能列为展示候选；原始结果完整保留，不重启、不替换。

[同相机实际曲面](data/dense-step/figures/fork.png) 对被排除的曲面留白；[材料圈高度诊断](data/dense-step/figures/sections.png) 和[生长分布](data/dense-step/figures/growth-measurements.png) 仍允许回读失败/不合格条件。全部非平面稳定性未评估。

| q | 路径 | 内/外峰 (.005) | 外缘细频 RMS | 最大面倾角 | 力∞ | 静态投影 | 展示候选 |
|---|---|---|---|---|---|---|---|
| 0.00 | common | 0/0 | 0.000000 | 0.000° | 3.08e-17 | certified_no_intersection | 是 |
| 0.01 | common | 4/4 | 0.000082 | 12.751° | 1.81e-08 | certified_no_intersection | 是 |
| 0.02 | common | 4/4 | 0.000244 | 18.647° | 1.49e-08 | certified_no_intersection | 是 |
| 0.03 | common | 4/4 | 0.000434 | 22.937° | 1.85e-08 | certified_no_intersection | 是 |
| 0.04 | common | 4/4 | 0.000631 | 26.416° | 1.79e-08 | certified_no_intersection | 是 |
| 0.05 | common | 4/4 | 0.000826 | 29.379° | 1.88e-08 | certified_no_intersection | 是 |
| 0.06 | common | 4/4 | 0.001016 | 31.980° | 1.78e-08 | certified_no_intersection | 是 |
| 0.07 | edge | 4/4 | 0.003845 | 60.067° | 1.98e-08 | certified_no_intersection | 是 |
| 0.07 | broad | 4/4 | 0.001196 | 34.311° | 1.8e-08 | certified_no_intersection | 是 |
| 0.08 | edge | 4/12 | 0.040613 | 63.098° | 1.99e-08 | certified_no_intersection | 是 |
| 0.08 | broad | 4/4 | 0.001366 | 36.431° | 1.96e-08 | certified_no_intersection | 是 |
| 0.09 | edge | 4/12 | 0.051432 | 70.994° | 1.98e-08 | certified_no_intersection | 是 |
| 0.09 | broad | 4/4 | 0.001525 | 38.379° | 1.92e-08 | certified_no_intersection | 是 |
| 0.10 | edge | 4/12 | 0.059782 | 77.591° | 1.91e-08 | certified_no_intersection | 是 |
| 0.10 | broad | 4/4 | 0.001674 | 40.185° | 1.73e-08 | certified_no_intersection | 是 |
| 0.11 | edge | 4/12 | 0.066602 | 85.981° | 1.84e-08 | certified_no_intersection | 否 |
| 0.11 | broad | 4/4 | 0.001813 | 41.870° | 1.92e-08 | certified_no_intersection | 是 |
| 0.12 | edge | 4/12 | 0.072159 | 92.309° | 1.77e-08 | unknown | 否 |
| 0.12 | broad | 4/4 | 0.001943 | 43.450° | 1.89e-08 | certified_no_intersection | 是 |

显著性 .005/.01/.02/.05 的完整局部峰表在 index.json，每个材料圈保留原顶点 ID、局部峰位置和 prominence；宽带频谱也有少量高次谐波，不等于出现更多局部细褶。

全新目录复算（仓库根）：

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.fork.replay --spec experiments/fork/data/dense-step/spec.json --out /tmp/fork-dense-new --native-dir /tmp/fork-native
uv run --locked python -m experiments.fork.report /tmp/fork-dense-new
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked python -m experiments.fork.audit /tmp/fork-dense-new --out /tmp/fork-dense-new/verification.json
```

与主例相比，首次非零载荷、负谱簇及实际扰动场也不同；这里只对比完整加载/选路谱系，不能把差异单独归因于步长或某个算法修复，更不能拼接两种历史。严格单因素比较仅在各自同源的 edge / broad 配对内部成立。
