# Terminus — A15 / iPhone 13 Pro / 27.0.1 (24A446) 变体

这是 `Revealer-team/Terminus` 的一个完整工作副本，已包含：

- 新增 `iPhone14,2` / `iPhone14,3` + `24A446` 的 `KRWTargetProfile`（`sources/krw/target_profile.m`）
- 对应的派生证据记录 `device_profiles/iphone14,2-24a446.json`
- demo overlay 图片换成自定义 400×400 透明 PNG（`demo/app/revealer_squircle.png`）
- `tests/audit_static.py` 已登记新 profile，`python3 tests/audit_static.py` 当前输出 `PASS`
- `.github/workflows/ios-ipa.yml`：macOS runner 直接产出未签名 IPA

## 上传并出包

```bash
# 把本目录内容作为仓库根上传（不要多套一层文件夹）
git init && git add -A && git commit -m "A15 24A446 profile + custom overlay"
git branch -M main
git remote add origin https://github.com/<你>/<仓库>.git
git push -u origin main
```

推送后 Actions 自动跑 `build-unsigned-ipa`。也可以手动 Actions → Run workflow。

产物：Artifacts → `Terminus-Demo-unsigned-ipa` → `Terminus-Demo-unsigned.ipa`（未签名，arm64e）。

安装：Sideloadly / AltStore / TrollStore 自签导入。

## 设备侧须知

1. 首次运行先点 App 内的 **RUN TESTS**（不是 demo），确认 `krw_init` 通过。
2. 再点 demo 的 **do it**，走完 kaslr → exploit → 3 段 remotecall → 回桌面看 overlay。
3. 冷启动 KASLR 需要联网抓 kernelcache；失败可重试。
4. 若上次运行留下 `Documents/bulk_session.open`，重启设备后再跑。
5. 该 profile 未做真机验证：`readSinkLowPlane/HighPlane = 235/236`、`hwxCPUSubtype = 3`、`exactBindVectorOffset = 0x160` 沿用 H11/H12；若 ANE 阶段失败或 panic，把 `Documents/Demo.log` 与 panic 的 `far:` 地址保留下来。

## 详细记录

见 [`docs/a15-24a446-bringup.md`](docs/a15-24a446-bringup.md)：kernelcache 获取、派生地址、构建链、
7 轮真机探针的结果与证据、已知失败点和下一步。原始日志在
[`docs/a15-24a446/evidence/`](docs/a15-24a446/evidence/)。

## 已核验内容

| 项目 | 状态 |
|---|---|
| staticKernelBase / imageSize / traceRing / textExec / hostVMInfo64 | 由 `tools/target_profile.py` 从真实 24A446 kernelcache 派生 |
| scratchBase `0xfffffff00adb9000` | `__DATA` 结束 `0xfffffff00adbc000` − `0x3000` |
| bulkRead / bulkReadAck 的 ctl+data 四个地址 | 内核表 `0xfffffff00acec0c8` 结构验证（slot 7 count=4、slot 2 count=0x0c、指针偏移 +0x29c/+0x1a0） |
| profile 表语法 | 抽出 `kProfiles[]` 以 C 语法检查通过（10 条） |
| `tests/audit_static.py` | PASS |

本变体只保留原有 KRW + RemoteCall demo 逻辑，不含越狱完整链、不含持久化。

## A15 demo 侧状态（2026-12-28）

demo 的 RemoteCall 闸门已接 A15：

- `demo/app/demo_target.h` / `.m`：`RCDemoTargetA15Phone24A446`（iPhone14,2 / 14,3 + 24A446）
- `demo/app/demo_run.m`：走 `RunDuo` 的 x1 分支
- `demo/app/remotecall/offsets_24a94425.h`：`KRWDuoRemoteCallTargetA15_24A446` + 60 字段模板

**但布局表还没填**，所以真机点 do it 会在 `duo_milestone.m:419` 的就绪检查处
失败（`KRWDuoRemoteCallOffsetsForCurrentTarget()` 返回 NULL），不会带占位地址进内核。
这是有意为之：占位地址进内核 = panic 或写偏。

静态闸门：

```bash
python3 tools/a15_offsets.py --kernelcache .fwcache/kernelcache.iphone14.fileset
# fields=60 filled=3 missing=57 -> exit 1，槽位保持关闭
```

已证/未证的完整推导记录见 `device_profiles/iphone14,2-24a446.layout.md`。
