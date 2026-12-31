# v3 命令说明勘误的原件历史副本

本目录保存 e469983 交付时的 README 与 v3 manifest 原始字节。勘误前已用标准 `seal experiments/overfold/data/v3` 验证通过（40 files / 23 sources）。当前 README 将写入操作移至唯一临时目录，当前 manifest 只更换 `sources["README.md"]`；40项数据与凭据及其摘要不变。

- `README.original.md` 原 SHA-256：`46946bf5b5ad5c45278ce5c9c4dcbe5b21c15322277c94962d3e3818e15a5813`
- `manifest.original.json` 原 SHA-256：`6c58c8ad5c8890b4e264f51d0023136a21ecda903d1bc800c431505bcb5c1733`

专用历史子目录位于 `data/v3` 之外，且不属于 `seal.inventory` 对实验目录直接子文件的来源扫描范围；没有修改扫描规则，也没有复制数据。旧 README 的写入示例仅为历史记录，不应再执行。历史 manifest 配合保留的原 README，可独立核对原清单中的每一项；当前标准 seal 与查看器仍按原机制核对当前文档来源。

从仓库根只读回读原件并验证「唯一变更为文档来源摘要」：

```sh
python3 - <<'PYCODE'
import hashlib
import json
from pathlib import Path

here = Path('experiments/overfold')
history = here / 'history/readme-erratum-20261229'
archive = here / 'data/v3'
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def require(ok, message):
    if not ok:
        raise SystemExit(message)

require(sha(history / 'README.original.md') == '46946bf5b5ad5c45278ce5c9c4dcbe5b21c15322277c94962d3e3818e15a5813', 'original README changed')
require(sha(history / 'manifest.original.json') == '6c58c8ad5c8890b4e264f51d0023136a21ecda903d1bc800c431505bcb5c1733', 'original manifest changed')
original = json.loads((history / 'manifest.original.json').read_text())
current = json.loads((archive / 'manifest.json').read_text())
for name, expected in original['files'].items():
    require(sha(archive / name) == expected, 'original data changed: ' + name)
for name, expected in original['sources'].items():
    path = history / 'README.original.md' if name == 'README.md' else here / name
    require(sha(path) == expected, 'original source changed: ' + name)
expected = json.loads(json.dumps(original))
expected['sources']['README.md'] = sha(here / 'README.md')
require(current == expected, 'unexpected manifest change')
print('Original 40 files / 23 sources verified; current manifest differs only in README source SHA-256')
PYCODE
```
