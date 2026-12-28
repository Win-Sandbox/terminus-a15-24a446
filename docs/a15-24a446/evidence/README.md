# 真机探针证据

按采集顺序排列。所有地址含 KASLR slide `0x375dc000`，基址 `0xfffffff03e5e8000`。

| 文件 | 对应构建 | 关键内容 |
|---|---|---|
| `layout_probe.log` / `.json` | probe（首版） | allproc 扫描 0 次，summary 停在 `not started` |
| `layout_probe_1.log` / `.json` | probe2 | `allproc not found (0 candidates, 0 reads)`；证明 scratch gate 判错 |
| `layout_probe_2.log` / `.json` | probe3 | `H11 read-gate count exceeds 0x100`，count=`0x1e2d5`，首读即拒 |
| `layout_probe_3.log` / `.json` | probe4 / sweep1 | `H12_COUNT_GATE cleared=1` 但值不变；5 组平面同一失败；首见 `copyout observed` |
| `layout_probe_4.log` / `.json` | console | 同一失败，`observed=0x000290c10020dd77` |
| `layout_probe_5.log` / `.json` | sweep2 | 前 3 组 kernelcache 下载失败（deinit 引起），后 4 组 `restore_verified=0` |
| `probe_matrix.json` | sweep1 | 5 组 sink 平面结果，全部 failed |
| `probe_matrix_1.json` | sweep1（重复采集） | 同上 |
| `probe_matrix_2.json` | sweep2 | 7 组 sink × 读模式结果 |

## 复现要点

- 每组候选会写入 `Documents/probe_matrix.json`，崩溃后续跑
- 读模式：`m0` 默认、`m1` prime-only、`m2` 放宽 restore 校验
- 每次运行的完整日志在 `Documents/layout_probe.log`，单组归档为 `Documents/probe_<index>.log`

## 摘要（数字）

- KASLR slide `0x375dc000`，base `0xfffffff03e5e8000`，`KRW_API INIT ready capabilities=0xbff`
- gate 计数单调递增：`0x1e2d5 → 0x2bf0a → 0x316ff → 0x36575 → 0x3b315`（活计数器）
- 同一目标地址三次读出不同值：`0x00025b9100197487` / `0x000290c10020dd77` / `0x0002814600247d83`
- bulk ack：`acknowledgement cache observed 0x0 instead of 0xfffffff0423568ec`
