# 证据与公开包核验

主例、较密步长、平面诊断与小网格档案各自保留原 `verification.json`、生产绑定、真实历史、配置和数值图表。这些凭据描述它们绑定的原版本；公开快照整理未重跑深审计或完整科学套件。

原始 `manifest.json` 保持原字节，原数值审计源码、物理依赖与全部科学档案继续逐字节核验。`package_seal.py` 在独立的当前包字节层，仅对固定路径与固定旧摘要的开发日志/过程报告执行公开排除；任何科学档案或依赖变更仍拒绝。被排除的过程记录重新进入包也拒绝。`package-binding.json` 描述公开包当前字节，不是新的数值通过凭据。

只读包检查：

```sh
uv run --locked python -m experiments.fork.seal
```

完整物理回算、生产、回放和平台差异边界见 [README](README.md)、[SOURCE-BOUNDARY](SOURCE-BOUNDARY.md) 与 [公开材料说明](../../docs/PUBLIC_SNAPSHOT.md)。有限网格、源版本、分支选择与未保存线搜索试探的限制保持不变。计数反例及平台网格差异诊断保留在 `evidence/`，机器进程与开发评审不公开。
