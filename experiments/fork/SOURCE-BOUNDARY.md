# 新复算的执行与来源边界

`production.execute`、`production.diagnose`、`python -m experiments.fork.production {fork,planar}` 和 `replay` 走同一个外层入口。冻结的 `run.py` / `planar.py` 与全部物理实现保持原字节；这里没有第二套求解器。

## 一次调用实际执行什么

1. 父进程只用标准库，序列化显式参数；未提供 spec 时传 `null`，不在父进程调用默认规格函数。
2. 从本 checkout 读取 `isolation.SOURCES` 列出的 Python / C / lock 字节，复制到操作系统独占临时目录。仅复制源码，不复制 pyc、已有共享库、结果或调用者对象。复制后对照 checkout 再检查一遍摘要，拒绝取样期间的变更。
3. 用当前环境的 `sys.executable -I -B` 启动新解释器，cwd 为私有快照；显式把快照的 `src` 和仓根置前，并限定 `experiments` 的搜索目录。拒绝 site 启动阶段预载的本地模块。`-I` 忽略 PYTHONPATH、用户 site 和调用者 cwd；私有树没有 pyc，`-B` 禁止生成 pyc。**单独使用 -B 并不能禁止读取已有 pyc**，这里由源码白名单复制消除读取路径。
4. 新解释器从这些字节导入冻结生产器、建模代码和默认 OPTIONS；默认 spec 也在这里求值。平面入口的显式 spec 由外层适配给冻结函数，不传递父进程函数、对象或数值状态。
5. 在实际 `PatchSheet.evaluate` / `NativePatchSheet.evaluate` 调用处观察后端与调用次数，保留原方法语义；native 的 build 和实例加载处观察实际编译描述、C 源摘要、机器、编译器命令与库摘要。父进程只传递 native-dir 的绝对路径，不创建构建目录、不推测缺失路径的别名。冻结生产器独占创建输出后，首次实际 `native.build` 才按既存祖先的真实文件身份选择位置：内嵌提示在已认领输出根下、外部提示在 native-dir 下建立独占空临时子目录，后续构建调用复用它，不加载该目录原有缓存。输出根自身、根内路径、符号链接和大小写别名均由此时的实际文件系统解析。保留实际加载库为输出中的 `native-library.so`，finish 与生产绑定完成后清理临时子目录；数值、编译、观察或绑定异常也经 finally 清理。native-dir 本身及必要父目录可以保留，已有缓存不改。
6. 在冻结生产器的实际独占 mkdir 成功返回后才记录本次根目录归属；竞争失败者直接退出，不写 runtime、库或生产凭据。子进程中的目录观察 hook 在 finally 恢复，创建成功后的真实异常仍留痕。返回或异常时再次核对私有源码摘要，并逐模块核对本地导入文件归属。保存原始 `runtime.json` 和独占创建的 `production.json`，再返回父进程。runtime 的请求、Python / NumPy / SciPy 版本、实际求值、构建、加载与源码清单均在新解释器里观察；不在事后根据审计机环境猜写。

`production.json` 新版本为 `fork.production/2`，绑定全部原始文件、runtime 摘要与生产外层源码；runtime 绑定源字节和实际加载库。核验先检查原始绑定，再检查 runtime 摘要、当前源码清单、请求/软件的一致性、实际后端与请求的一致性、native 构建/加载和保存库的相符。fork 三臂原始历史里的后端、软件和物理来源也须相符。平面原始材料输入须等于请求 spec 的 common，探针仍由独立深审计核对。改 production 中 backend、Python、NumPy，或改 runtime 中物理来源、构建字段，均会拒绝。

Python API 新增可选 `diagnose(..., spec=...)`，CLI planar 也接受 `--spec`；省略仍使用原默认。子进程数值异常向调用者表现为 `subprocess.CalledProcessError`；已创建输出时保留可得原始输入、结果、runtime 和 `outcome=exception`。不完整共同前史仍保留失败帧与 failure.json，不签发完整分叉通过。输出目录已存在时在父、子两处拒绝。

## 历史与受信条件

原固定 `v1`、`dense-step`、`planar-v1` 身份表、生产凭据和原始数据均未改变。原 `small-v2` 是一个缺少 runtime 的旧 production-time 记录；仅以其**原 production.json 的完整固定 SHA-256**加原始清单核对接受，不更改该记录，不补写来源，不允许其他新目录以 schema /1 进入兼容路径。既有历史深审计继续走原强度。

这是一道防缓存旧状态、异地导入和误改记录的本地完整性边界。信任本地解释器、已安装的 NumPy/SciPy 和标准库、site 启动环境、编译器/链接器、操作系统，以及正式入口的启动代码。保留 CC、PATH 和线程设置；不声称隔离恶意编译器、篡改 site/.pth、本机同权限攻击者，或同时重写源码、原始输出和全部凭据。这里不对第三方包逐文件认证，也不承诺跨平台/后端的非凸逐位相同或重放未保存的线搜索。临时快照计算期间 checkout 的后续编辑不进入计算；若审计时 checkout 已不同，来源核验会拒绝，须回到记录对应的版本再审计。

## 可复算的小网格探针

```sh
uv sync --locked --extra plot
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked pytest -q experiments/fork/test_isolation.py
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked pytest -q experiments/fork
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 uv run --locked --extra plot pytest -q tests experiments
uv run --locked python -m experiments.fork.seal
```

`test_isolation.py` 真实运行 12×3、planar upper=.05 / bisections=1，fork 使用 `data/small-v2/spec.json` 的三个共同载荷与两个分支载荷。两后端的干净原始新目录分别经全新解释器深审计。旧状态反例在独立私有 checkout 中依次改源码、加载旧定义、恢复磁盘：rcond、brenth 导入、evd 驱动、OPTIONS；另构造尺寸/mtime 均匹配的有效旧 pyc，以及从另一个 checkout 导入的旧物理模块。每例覆盖两后端、fork/planar、API 与 CLI，逐数组等于干净运行，源码、软件、请求、导入归属与求值次数相同，并通过新进程深审计。native 二进制摘要逐次与实际加载库对应，不要求独立构建的库字节相同。默认值测试只缩小私有副本的源码默认网格，不改交付的冻结源码；让父进程默认规格和 OPTIONS 不可用，仍与同一源码的干净默认运行相同。额外测试直接覆盖 production fork CLI。

单改来源/软件/请求/构建和加载库的反例使用独立新进程审核，原七类数值与加载改错及两道独立核验保留。另有只刷新 runtime 外层摘要的控制，要求源码、软件、flags、C 源、二进制、加载身份和实际后端的语义检查独立拒绝；缺 runtime、降级 schema、不同审计环境下的只读性与 parent 后端覆盖也有回归。损坏的同名 native 缓存保持原样，本次另建库并深审计通过。归档失败测试在私有副本的真实 native 求值之后抛错，确认原始诊断、运行观察和加载库留存、失败拒签、父进程 hooks 未变；仅恢复磁盘后，仍缓存失败函数的父进程也能重新生产并通过新进程深审计。此处小网格证明运行与来源机制，不替代 192×40 物理形态证据，也不构成审美或真实材料结论。执行结果见 [公开核验边界](VERIFICATION.md)。

同路径竞争回归用 trace 和有超时的文件屏障只控制调度：先暂停已过预检的 API 调用，再让另一后端的 CLI 独占创建输出根，恢复 API 使其 mkdir 失败。胜者仍暂停时要求输出根为空，随后放行胜者并做新进程完整深审计。fork/planar 和两种胜者后端全部覆盖；不替换求解结果或模拟生产函数。固定历史单改 schema 拒绝；私有源码副本真实耗尽共同前史预算时保留 failure.json 和 incomplete production 诊断。

## 2026-12-29 构建目录时序回归

`test_build_lifecycle.py` 用真实编译器转发记录 cc 实际收到的临时路径、编译时输出根存在性及产物摘要。两种生产均覆盖已有目录、输出根自身、内嵌路径、符号链接和两侧均缺失的 `Out` / `out/build`；核对仅编译一次、复用实际加载库、finish 后实际临时路径不存在，并做全新进程深审计。大小写别名行须在大小写不敏感卷额外运行，普通 Linux /tmp 的同名测试只覆盖大小写敏感行为。

API / CLI 的普通文件构建路径与真实编译失败均在正式生产器认领后发生，保留请求、可得原始输入、runtime 与 outcome=exception，异常 stderr 保留路径诊断，失败目录不允许重写。已存在输出的符号链接拒绝不创建构建父目录；原四组竞争屏障额外核对胜者尚未建模、失败者 mkdir 失败时双方构建父目录均未创建。实际 native 求值后归档失败的旧回归额外核对临时目录释放。

## 分版字节绑定

Owner 续行裁定后，`python -m experiments.fork.seal` 只读入口使用 `package_seal` 完整核对当前包；`python -m experiments.fork.package_seal --write` 仅生成当前 `package-binding.json`，不签发数值审计。冻结 manifest 的精确 SHA-256 与七个被替换文件的历史摘要固定在实现中；其旧字节保存为 historical-sources/<sha>.txt。其余旧文件、原依赖、原数据和凭据必须直接匹配当前磁盘，不能使用历史源码替换权限。所有新增文件、现行源码、测试、说明、日志、历史源码快照及冻结 manifest 另由当前包清单逐文件绑定，新增/删除也拒绝。仅排除清单自身和 Python 字节缓存。

原 `seal --write` 的严格深审计凭据前置不变，当前版本仍因旧 verification 的来源摘要不同而拒绝；不能用包字节通过推导历史数值审计重新通过。四套 x86 审计失败原样保留，原 verification 与 manifest 不改。新结果仍必须经生产来源验证与真实深审计，不进入旧档权限。

Round01修订：输出已认领仍不意味着可以预建其任意子树。首次build在认领后先解析完整路径，再沿该目标的实际存在祖先用samefile核对已认领根归属；内嵌提示（包括未来runs/common、runtime.json下的路径）只在已认领根下分配独占临时目录，不创建提示子树，避免抢占生产器及凭据路径。外部普通文件仍真实报错并留痕。

Round02修订：必须在输出已认领后先解析完整提示（含符号链接和缺失分量之后的`..`），再按该目标的实际存在祖先做samefile归属检查。实际mkdir只使用同一已解析目标，不能对判定时已丢弃的原串尾段另行递归创建。由此同时覆盖绕入输出与绕出到外部文件；不是仅修正内嵌方向。

Round03修订：内嵌提示的临时目录父级也必须在认领后严格解析为真实输出根。不能在已解析提示判归属后改回带符号链接和`..`的原始输出串；Python 3.12 tempfile返回的词法绝对路径会改变该串的文件系统语义。两生产入口的输出`link/../Out`回归分别核对cc归属、真实根无临时残留、词法根未创建，以及来源与新进程深审计。
