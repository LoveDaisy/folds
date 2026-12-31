# 复算、渲染与编码

## 环境

入口 `run.py` 与轻量检查 `check.py` 只用 Python 标准库，要求 Python 3.9+。求解器不依赖旧研究仓的 Python 包或数据。构建需要 C++17 标准库（含 filesystem）；前两幕可启用 OpenMP，或 `--serial` 编译。第三幕需要 NVIDIA CUDA 工具链和匹配的 GPU，没有 CPU 求解分支。

| 环节 | 已有环境依据 | 可移植边界 |
|---|---|---|
| C++ | 核对环境 GCC 13.3.0；本机轻量编译 Apple Clang 16.0.0 | C++17；不强制 `-march=native`；macOS 默认用 `--serial`，或自行配置支持 OpenMP 的编译器 |
| CUDA | 核对环境 CUDA 13.0，nvcc V13.0.88；原展示目标 sm_120 | `--cuda-arch` 适配目标 GPU；其它架构未验证，不能保证编译或数值一致 |
| Blender | 原制作说明记录 Blender 4.5.18 LTS，Cycles CUDA | 脚本使用 Blender 4.5 API、`bpy`、`mathutils`；无需 pip 安装；可选 CPU 渲染。当前未实际重渲染 |
| 编码 | 原制作说明记录 ffmpeg 6.1.1；本机可用 8.0.1 | MP4 需要 libx264；WebP 需要 libwebp。只编码，无音轨 |

这些是可追溯的环境版本，不是新承诺的锁文件或跨平台数值保证。并行累加、无序容器遍历、随机分布库实现和 GPU 原子操作都可能改变细节。每次复算应保存版本、完整命令、线程数、stdout/stderr 和结果摘要；原 solver 的 stats/meta 并不覆盖全部输入。

## 按步骤运行

在仓库根目录使用一个全新的输出根。入口默认只打印 shell 可读命令，**加 `--execute` 才执行指定一步**。它不会自动启动下一步；build 和 solve 也不会触发渲染。每个目标文件/目录必须不存在，防止旧序列混入新结果；失败后请检查已有产物并另选新输出根。

```sh
# 同一 solver 在一个输出根只需 build 一次。
python3 studio/run.py build sparassis --out outputs/studio-new --execute
# macOS 没有 OpenMP 时：CXX=clang++ python3 studio/run.py build sparassis --out outputs/studio-new --serial --execute
OMP_NUM_THREADS=16 python3 studio/run.py solve sparassis --out outputs/studio-new --execute
python3 studio/run.py still sparassis --out outputs/studio-new --device cpu --execute
python3 studio/run.py sequence sparassis --out outputs/studio-new --device cpu --execute
python3 studio/run.py encode sparassis --out outputs/studio-new --execute
```

可设 `CXX`、`NVCC`、`BLENDER`、`FFMPEG` 为单个可执行文件路径（含空格也可），不接受拼在其中的参数。CUDA 构建示例：

```sh
python3 studio/run.py build brain --out outputs/studio-new --cuda-arch sm_120 --execute
python3 studio/run.py solve brain --out outputs/studio-new --execute
```

完整生产规模的求解、渲染与科学检查应在合适的计算环境运行。只想检查交付可读可编译时，使用后文的轻量入口。

| case | 共用 build | solve 输出 | still / sequence / encode |
|---|---|---|---|
| sparassis | diff_growth | 放射薄片，108帧 | 三步均可 |
| wood-ear | diff_growth | 三耳丛，108帧 | 三步均可；材质 wood_ear |
| collision-on / collision-off | diff_growth | final，无序列 | still |
| walnut | walnut_growth | 子叶、壳、meta，108帧 | 三步均可 |
| cage-off / thick-from-start | walnut_growth | final、meta，无序列 | still |
| brain | brain_fem | 表面108帧、final、剖面 | 三步均可 |
| ell-thick / ell-med / ell-thin | brain_fem | final，无序列 | still；可进一步合成 matrix |

每组数值取自 [recipes.json](recipes.json) 及源码预设；`basis` 给出依据。要更换参数，可编辑自己的配方副本，或运行打印出的命令并显式修改 CLI。原始 CLI 不校验所有参数范围，甚至未知 preset/shape 可能落入默认分支；只使用列明的名称与合理正值。不要将 `--steps`、`--frames`、重网格周期设为非法值。

输出树为 `<out>/bin/<solver>` 与 `<out>/<case>/{meshes/,hero.png,frames/,growth.mp4}`。solver 以 `frame_0000.obj` 起编号，renderer 按排序读取，抽样后重新连续编号为 `frame_0000.png`。相机/灯光/落地平移参考 final 固定；不改写输入 OBJ。PNG 是经过呈现处理的结果，原始表面仍在 meshes。

## 渲染变体

`run.py` 为所有 still/sequence 选择 1080×1080、64 samples、CPU（可 `--device cuda`），其它相机/材质保留源码默认。这是统一的新配方，非遗失制作命令的替代声明。更高分辨率、俯视、逆光和线框可直接调用 renderer；Blender 的脚本参数一律放在 `--` 后。`--python-exit-code 1` 让脚本异常传播为失败。

```sh
# 用已复算的网格；输出到自己的新文件名。
blender --background --factory-startup --python-exit-code 1 --python studio/src/render_specimen.py -- \
  --mesh outputs/studio-new/sparassis/meshes/final.obj --preset sparassis --style split \
  --out outputs/studio-new/sparassis/split.png --device cpu

blender --background --factory-startup --python-exit-code 1 --python studio/src/render_specimen.py -- \
  --mesh outputs/studio-new/wood-ear/meshes/final.obj --preset wood_ear --lighting backlit \
  --out outputs/studio-new/wood-ear/backlit.png --device cpu

# 核桃半壳：不传 shell-upper 可只保留下壳与隔板。
blender --background --factory-startup --python-exit-code 1 --python studio/src/render_walnut.py -- \
  --mesh outputs/studio-new/walnut/meshes/final.obj \
  --shell-cradle outputs/studio-new/walnut/meshes/shell_cradle.obj \
  --shell-septa outputs/studio-new/walnut/meshes/shell_septa.obj --shell-style wood \
  --out outputs/studio-new/walnut/in-shell-wood.png --device cpu

# 大脑剖面：outer/cap 必须来自同一次求解的同一剖切。
blender --background --factory-startup --python-exit-code 1 --python studio/src/render_brain.py -- \
  --mode cutaway --outer outputs/studio-new/brain/meshes/cutaway_outer.ply \
  --cap outputs/studio-new/brain/meshes/cutaway_cap.ply \
  --out outputs/studio-new/brain/cutaway.png --device cpu

# 先分别 solve 三档 ell-*；由左至右传 thick,med,thin。
blender --background --factory-startup --python-exit-code 1 --python studio/src/render_brain.py -- \
  --mode matrix --meshes outputs/studio-new/ell-thick/meshes/final.obj,outputs/studio-new/ell-med/meshes/final.obj,outputs/studio-new/ell-thin/meshes/final.obj \
  --azimuth -90 --out outputs/studio-new/brain/matrix.png --device cpu
```

核桃 `--shell-style` 另有 `glass`、`frosted`、`frosted_amber`。前两幕的 Solidify 均为视觉厚度，之后的 Subsurf、平滑法向、程序凹凸、SSS、AO 与灯光不回流求解。核桃 wood 壳还加视觉位移。序列入口将核桃 `--thickness-ratio` 设为 .46 并读 meta；实际厚度公式含 `.65+.35*smoothstep(u)` 的呈现增厚及 .012 下限，不等于求解中的材料厚度。脑单图/矩阵/序列默认细分一级，剖切保留顶点颜色；渲染网格都不能拿来充当原求解表面的接触证据。

## 媒体对应与编码

下面的 `web/story/media/` 是展览素材的相对身份，不要求此源码目录附带媒体。已有 WebP/MP4 不用于反推缺失几何或参数。

| 展览素材（相对 web/story/media/） | 复算来源与呈现方式 |
|---|---|
| stage1/sparassis-{hero,top,split-wireframe}.webp、sparassis-growth.mp4 | sparassis final / sequence；普通、俯视、split 视角 |
| stage1/wood-ear-{hero,backlit}.webp、wood-ear-growth.mp4 | wood_ear_cluster 几何 + wood_ear 材质；普通/逆光 |
| stage1/collision-compare.webp | collision_off 与 collision_on final 分别渲染，再并排排版 |
| stage2/walnut-{hero,top}.webp、walnut-growth.mp4 | walnut_hero final / sequence；源码支持逐帧视觉增厚 |
| stage2/walnut-in-shell{,-wood,-glass}.webp | 同一 kernel，加解析下壳/隔板；分别磨砂、木质、玻璃材质 |
| stage2/walnut-cage-compare.webp、walnut-thickness-compare.webp | walnut_hero 分别与 cage_off、thick_from_start 并排排版 |
| stage3/brain-{hero,top,cutaway}.webp、brain-growth.mp4 | bilateral_brain final / 剖切对 / 序列 |
| stage3/brain-thickness-matrix.webp | smooth_ellipsoid 三档 h，matrix 模式 |

top 可在相同参考网格下将 elevation 调至接近 90°。这些对应描述展示用途；原相机、曝光、视觉厚度、取帧/末帧停留、对照图排版和 WebP 压缩参数未全部恢复。入口编码为**24fps、无音轨、H.264 CRF20、yuv420p、faststart**，108 帧输出 4.5 秒；不要把它当作已有视频的精确剪辑。没有自动末帧停留或插值，也没有用时间刻度声称真实生长速度。

```sh
# 已有新 PNG 单帧转 WebP 的示例（质量80是新选择）。
ffmpeg -nostdin -n -i outputs/studio-new/sparassis/hero.png \
  -frames:v 1 -c:v libwebp -quality 80 outputs/studio-new/sparassis/hero.webp
```

## 轻量验收

```sh
# 输出目录必须全新且在源码外；不会启动 Blender、CUDA 或生产求解。
python3 studio/check.py --out outputs/studio-check
```

检查读取六份源码 SHA256、编译/语法、用极小步数运行前两幕、回读有限坐标和索引/元数据，检验入口命令能被对应原 parser 接受，并在有 ffmpeg 时用两张合成小图检查编码链路。具体范围见 [PROVENANCE.md](PROVENANCE.md)。完整科学和浏览器套件、生产分辨率 CUDA、实际 Blender 渲染及视觉判断仍需另行执行。
