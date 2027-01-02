# Terminus — A15 / iPhone 13 Pro / 27.0.1 (24A446) 变体

这是 `Revealer-team/Terminus` 的工作副本（仓库：https://github.com/Win-Sandbox/terminus-a15-24a446），
目标设备 **iPhone14,2（13 Pro）/ iPhone14,3（13 Pro Max）+ iOS 27.0.1 (24A446)**。

## 当前状态（2027-01-02 审计后）

**结论：A15 上 KRW 初始化与 ANE 模型加载已通，但内核读写尚未打通，overlay demo 不能运行。**

| 项目 | 状态 |
|---|---|
| profile 地址（staticBase / imageSize / scratch / traceRing / textExec / hostVMInfo64） | 已从精确 24A446 kernelcache 派生，真机 `EXACT_SCRATCH` 验证吻合 |
| bulk 缓存表地址与 flavor 映射（slot 7 = flavor 3，slot 2 = flavor 5） | 已从内核缓存表和 `host_statistics64` 反汇编双重验证 |
| KASLR（含离线缓存命中） | 真机通过（如 slide `0x375dc000`，base `0xfffffff03e5e8000`） |
| ANE 载体加载（subtype 3，`read_h12` / `write_max` / `write_exact6` / `zero_h12`） | 真机加载并执行；**必须走 direct precompiled 路线**（clone 报 `bad program image, underlying 0x13`） |
| 内核写 | **未落地**：所有 store 报告 `post-store-reject` 但目标字节不变 |
| 内核读 | **未证实**：`observed == baseline`（sink 槽未被写入），5 组候选平面结果一致 |
| bulk ack | **失败**：slot 2 / flavor 5 恒返回 12 个零字；10 个 slot、8 组 `(flavor, slot)` 均失败 |
| A15 RemoteCall 偏移表 | **未派生**（60 字段仅填 `thread_zone_element_size = 0x790`，`allproc == 0` 保持关闭） |

### 代码如何反映上述状态（本次审计调整）

1. **公开读写 API 在 `sources/krw/krw_api.m` 加 A15 门闸**：A15 上 `kreadbuf`、`kwritebuf`、
   `kmax64`、`kzero64`、`kwrite64_exact`、`kwrite64_observed`、bulk session、两个 probe 入口共 9 处
   默认返回 `KRWStatusNotReady`（门闸放在 `@try` 内，`@finally` 保证解锁）。
   - **为什么不改 profile `.capabilities`**：查源码确认 `ArbitraryMappedWrite` 驱动 `krw_init` 里的
     `EXACT_SCRATCH` 准备分支（`krw.m:2157`），去掉它会让初始化改走未在真机测过的 `profile-read-only` 分支。
     因此保留引擎内部初始化用的能力位，只拦公开 API。
   - 门闸放在 `krw_api.m`，不会拦截引擎内部为初始化而做的写入。
   - 做 bring-up 写后读回实验时，在 App 的 `Documents/enable_a15_krw_io` 写入 `1` 即可临时解锁，无需重编译。
   - 注意：**self test 在默认（未放门闸）状态下会返回被拦截的 `NotReady`；要跑完整 self test 先创建上述解锁文件。**
2. `demo/app/demo_run.m`：A15 点 **do it** 会**在进入 `RunDuo` 之前提前失败**，并在 `Documents/Demo.log`
   写明原因（写未落地 + RemoteCall 偏移表 `allproc == 0`），不再启动无用 worker 或走 x1 专属路径。
   `duo_milestone.m` 本身的 `allproc == 0` 空指针闸门继续作为第二道防线。
3. `demo/app/remotecall/layout_probe.m`：恢复为**纯只读**（不再包含 `krw_kwrite*` 调用），
   `demo/tests/audit_static.py` 的只读断言重新通过。
   - **self test** 会先清除全部 probe 覆盖参数（plane / read mode / carrier route / ack slot / ack flavor），
     再按 profile 自身配置跑 `krw_run_probe()`；当前预期在能力位处失败（未封印读写）。
   - **stats** 纯 userland 调 `host_statistics64`（不碰 KRW、不写内核），用于查看 flavor 缓存。
   - **layout probe** 的多参数 sweep 目前会受能力位影响在 `krw_kreadbuf` 处直接失败（返回 NotReady），
     属预期行为，用来扫参数没有意义，直到读写打通后再用。
4. `demo/app/remotecall/preflight.m`：legacy preflight 错误文案改为准确描述（仅 `iPad16,1 / 24B156`）。
5. 审计脚本（本机实测输出）：
   - `python3 tests/audit_static.py` → `PASS`
   - `python3 demo/tests/audit_static.py` → `PASS`（其中新加了 A15 公开 API 门闸与 do it 早停断言）

## 构建与侧载

Actions workflow `.github/workflows/ios-ipa.yml` 包含两个 job：

- `build-arm`：`macos-26`（Xcode 26.6 / iOS 26.5 SDK）
- `build-intel`：`macos-15`（iOS 18 SDK，`IPHONEOS_DEPLOYMENT_TARGET=18.0` 回退）

两个 job 都产出 `arm64e` 未签名 IPA（`IPHONEOS_DEPLOYMENT_TARGET=27.0` 在 26.5 SDK 下只是警告）。
新增 `sources/krw/vm_stats64_shim.h` 固定 27.0 的 104 字 `HOST_VM_INFO64` 布局，解决 Xcode 26 SDK
只有 62 字布局导致的 `_Static_assert` 编译失败。

侧载用 Sideloadly / AltStore / TrollStore 自签即可。App 里实际存在的按钮是：

- **do it**：overlay demo（A15 当前会提前失败并记录原因）
- **layout probe**：布局候选扫描（只读；默认因 A15 门闸返回 NotReady，解锁 `enable_a15_krw_io` 后可跑）
- **self test**：按 profile 配置跑 KRW 自检（默认被 A15 门闸拦下；创建 `enable_a15_krw_io` 后可跑）
- **stats**：只读 dump `host_statistics64` flavor 1..15（**当前唯一在 A15 上有意义且完全只读的验证**）

冷启动 KASLR 需要联网解析 kernelcache；若 `Caches/` 已缓存 kernelcache 会显示 `KASLR CACHE HIT`，
不要删除它。若 bulk 会话残留标记 `Documents/bulk_session.open` 挡路，重启设备。

## 参考资料

- 完整 bring-up 记录与历次真机证据：[`docs/a15-24a446-bringup.md`](docs/a15-24a446-bringup.md)
- 原始真机日志：`docs/a15-24a446/evidence/`
- RemoteCall 结构布局推导状态：`device_profiles/iphone14,2-24a446.layout.md`

本变体只保留原有 KRW + RemoteCall demo 逻辑（外加只读探针/自检按钮），不含越狱完整链、不含持久化。
