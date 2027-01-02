# A15（iPhone 13 Pro） / iOS 27.0.1 (24A446) bring-up notes

本文件记录把 Terminus 的 KRW + RemoteCall demo 移植到 **A15** 的完整过程、已验证结论、
失败点证据和下一步。所有数字都来自本仓库对应的内核缓存或真机日志，未标注来源的即为推断。

- 设备：iPhone 13 Pro（`iPhone14,2`，d63ap）
- 系统：iOS 27.0.1，build `24A446`
- 同一份 kernelcache 也覆盖 `iPhone14,3`（d64ap），ZIP 成员同名同大小
- 只做 KRW 读 + RemoteCall demo，无越狱链、无持久化

---

## 1. Kernelcache 获取

整包 IPSW 11.3 GB，不下载。Apple CDN 支持 Range（206），只取 ZIP 成员
`kernelcache.release.iphone14`：

| 项 | 值 |
|---|---|
| 压缩成员大小 | 21,104,112 B |
| 解压后 fileset | 67,108,864 B（0x4000000） |
| 外层 | IM4P `krnl`，`KernelManagement_host-514.2.2`，未加密 |
| 内部 | LZFSE `bvx2`，1179 个块，块头 `bvx2` + u32 `n_raw`，求和 = 0x4000000 |
| kernel sha256 | `d99b7719ad4b367db264a7682806aecaf6e0621c6761d07325a58337319d4238` |

工具：`scripts/fetch_kernelcache.py`（本仓库未附带，见附录 A 的命令）。
注意：iSH 环境下 `lzfse` CLI 会 segfault，需自写单次 `lzfse_decode_buffer`。

---

## 2. 派生出的 profile

`tools/target_profile.py` 输出 + 段表解析 + 内核表结构核对：

| 字段 | 值 | 来源 |
|---|---|---|
| `staticKernelBase` | `0xfffffff00700c000` | 脚本派生 |
| `imageSize` | `0x3f40000` | 脚本派生 |
| `traceRingBase` | `0xfffffff00af0c280` | 脚本派生 |
| `traceRingCounter` | `0xfffffff00af24280` | 脚本派生（+0x1ca28） |
| `textExecBase` | `0xfffffff00a1ac000` | 脚本派生 |
| `hostVMInfo64ControlBase` | `0xfffffff00acec0f0` | 脚本派生（表 +0x28） |
| `hostVMInfo64DataBase` | `0xfffffff00ad7a650` | 脚本派生 |
| `hostVMInfo64Size` | `0x1a0` | 与 27.x 一致 |
| `scratchBase` | `0xfffffff00adb9000` | `__DATA` end `0xfffffff00adbc000` − `0x3000` |
| `bulkReadControlBase` | `0xfffffff00acec1e0` | 内核表 slot 7 |
| `bulkReadDataBase` | `0xfffffff00ad7a8ec` | entry1 data +0x29c |
| `bulkReadAckControlBase` | `0xfffffff00acec118` | 内核表 slot 2 |
| `bulkReadAckDataBase` | `0xfffffff00ad7a7f0` | entry1 data +0x1a0 |
| `hwxCPUSubtype` | `3` | H11 家族（未在本 build 验证） |
| `readSinkLow/HighPlane` | `235 / 236` | H11/H12 旧值（未验证，见 §6） |

ANÉ 驱动：`com.apple.driver.AppleH11ANEInterface`（不是 H13），因此复用
`read_h12_template` / `zero_h12_template` 载体。

### 2.1 host_statistics64 缓存表（已验证）

`0xfffffff00acec0c8`，stride `0x28`，直接读内核缓存得到：

```
[ 1] 0xfffffff00acec0f0  ptr 0x3d76650 | count 0x68   host_vm_info64
[ 2] 0xfffffff00acec118  ptr 0x3d767f0 | count 0x0c   ack 槽（12）
[ 7] 0xfffffff00acec1e0  ptr 0x3d768ec | count 0x04   bulk 槽（4）
```

指针字段 = VA − `0x7004000`，故 slot 1/2/7 的实际地址与上表一致，偏移差为
`+0x1a0` / `+0x29c`，与其它 27.x profile 完全同构。

### 2.2 段表

```
__TEXT        0xfffffff00700c000
__DATA_CONST  0xfffffff007bb0000 .. 0xfffffff007c84000
__DATA        0xfffffff00ace8000 .. 0xfffffff00adbc000   (__bss end 0xfffffff00adb9f38)
fileset entries 251
```

---

## 3. 构建链

- `demo/Demo.xcodeproj`：`ARCHS=arm64e`，`IPHONEOS_DEPLOYMENT_TARGET=27.0`，Bundle `com.forcequit.demo`
- 本机只有 **Xcode 26.6 / iOS 26.5 SDK**，`HOST_VM_INFO64` 仍是 62 字（248 B），而 27.0 内核是 104 字（416 B）
  - 原仓库的 `_Static_assert(sizeof(vm_statistics64_data_t) == 0x1a0)` 因此编译失败
  - 解决：`sources/krw/vm_stats64_shim.h`，本地定义 `uint32_t words[0x68]`（=416 B）+ 重定义
    `HOST_VM_INFO64_COUNT=0x68`；`krw.m` 内两处类型引用改为 `vm_statistics64_ios27`
- 未签名 IPA：`CODE_SIGNING_ALLOWED=NO`，`zip Payload`
- GitHub Actions：
  - `build-arm`：`macos-26`，Xcode 26.6
  - `build-intel`：`macos-15`，`IPHONEOS_DEPLOYMENT_TARGET=18.0` 回退
  - 原因：macOS arm64 池多次 15 分钟未获分配（`The job was not acquired by Runner of type hosted`），
    Intel job 1m43s 完成且产物同样是 `arm64e (caps: PAC00)`

---

## 4. 真机探针campaign（按时间顺序）

| # | 构建 | 关键改动 | 结果 | 证据 |
|---|---|---|---|---|
| 1 | probe | 首个 `layout probe`，allproc 扫描 | `allproc not found (0 attempts)`，summary 停在 `not started` | `evidence/layout_probe.log` |
| 2 | probe2 | 强制写 summary + `layout_probe.log` 落盘 | `allproc not found (0 candidates, 0 reads)` | `evidence/layout_probe_1.log` |
| 3 | probe3 | 放宽 scratch gate（proof 窗口包含性） | 读第 1 页即失败：`H11 read-gate count exceeds 0x100`，count=`0x1e2d5` | `evidence/layout_probe_2.log` |
| 4 | probe4 | 冻结后清零 gate 字 | `H12_COUNT_GATE cleared=1` 但值不变（`0x2bf0a`），仍 gate 失败 | `evidence/layout_probe_3.log` |
| 5 | sweep1 | 5 组 sink 平面扫描 | 5/5 同一失败；出现 `copyout observed=0x00025b9100197487`，`restore_verified=0` | `evidence/layout_probe_3.log` |
| 6 | console | 加实时日志窗口 | 同上，`observed=0x000290c10020dd77` | `evidence/layout_probe_4.log` |
| 7 | sweep2 | sink × 读模式（relaxed / prime-only） | 前 3 组 `krw_init failed: could not download the exact-build kernelcache`（deinit 触发重新联网）；后 4 组 `restore_verified=0` | `evidence/layout_probe_5.log`, `evidence/probe_matrix_2.json` |
| 8 | sweep3 | 放弃 deinit、读模式改为每次调用生效、每组独立日志 | 待跑 | — |

### 4.1 gate 计数是活计数器（重要）

同一地址 `relay+0x70` 在连续几次启动中：

```
0x1e2d5 → 0x2bf0a → 0x316ff → 0x36575 → 0x3b315
```

单调递增 → 这是 `vm_statistics64` 里的真实统计量（与开机时长相关），
不是我们写入的值。所以“清零”如果不落地（见 §5.2），gate 每次都会不同地失败。

### 4.2 读到的数据在变（重要）

对同一目标地址 `0xfffffff0422c4000`（= `__DATA` 起点 + slide）：

```
0x00025b9100197487
0x000290c10020dd77
0x0002814600247d83
```

三次不同。若读路径正确，`__DATA` 起点内容在一次开机内应稳定不变。
这说明 copyout 的落点/来源并不是目标页，而更像 relay 自身或未初始化槽位。

---

## 5. 已确认可用 / 已确认不可用

### 5.1 可用

- KASLR：`KASLR CACHE HIT slide=0x375dc000 base=0xfffffff03e5e8000`，与静态基址一致
- `EXACT_SCRATCH`：`base=0xfffffff042395000`（= `0xadb9000 + slide`），82 次 write 完成，`exact_store=ready`
- 载体加载：`templates verified (read/write_max/write_exact/zero64) hwx_subtype=3`
- `KRW_API INIT ready capabilities=0xbff`（约 2.1–2.2 s）
- 说明 §2 的地址表（static base / imageSize / scratch / traceRing / 两个 hostVMInfo64 基址）在 A15 上成立

### 5.2 不可用

| 问题 | 日志证据 | 判断 |
|---|---|---|
| bulk ack 槽 | `acknowledgement cache observed 0x0 instead of 0xfffffff0423568ec`；`KBULK END partial=1 ack_ready=0` | flavor 5/count 12 在本 build 未命中 slot 2；候选 slot 8（`0xfffffff00acec208` / backing `0xfffffff00ad76900`） |
| 所有 store 都不落地 | 每条 `transport=post-store-reject`；清零后值不变 | 写路径在 A15 上语义不同（或恢复目标不可写） |
| restore 校验恒失败 | `restore_verified=0`，两次 `RESTORE_RETRY` 仍 0 | 与上一条同源 |
| copyout 数据不稳定 | §4.2 三个不同值 | 读落点错误，而非平面选错（5 组平面同一结果） |

---

## 6. 探针工具本身踩过的坑（避免重复）

1. `KRWInfo.reversibleScratchBase` 返回的是**写证明窗口**（`scratch + proofOffset`，span `0x40`），
   不是整块 `0x3000` scratch。早期 gate 用“它 + size == __DATA end”判断，直接 0 次扫描。
2. `krw_deinit()` 会丢掉 KASLR 缓存状态，之后 init 需要联网重新解析 kernelcache，
   离线时表现为 `could not download the exact-build kernelcache`。扫描期间不要 deinit。
3. `_readPrimeOnly` 原本只在 init 时读取，运行中改模式无效；现改为每次读现场计算。
4. `layout_probe.log` 每次运行都覆盖，多候选扫描会丢证据；现在每组另存 `probe_<index>.log`。

---

## 7. 下一步

优先级从高到低：

1. **sweep3 结果**：确认 `mode 2`（放宽 restore 校验）能否让单次读跑通。
   若通，直接得到 `allproc` 与 proc/task 字段偏移。
2. **ack 槽自动试探**：往 slot 2 / slot 8 写 sentinel，用 flavor 5/count 12 读回，命中者即 ack 槽。
3. **离线反汇编**：`AppleH11ANEInterface`（fileset 内 `0xfffffff007440260`），
   属性分派里 `cmp w23, #0x581` 位于 `0xfffffff008a42954`，其目标 `0xfffffff008a42aa4` 是
   PlanarMap 处理入口。需要从中反出：A15 的 plane 合法集合、结果写回用的栈槽（对应
   `readSinkLowPlane`）、以及消费端读取的 count 字段偏移（对应 `aux + 0x48` 假设）。
4. RemoteCall offsets：`demo/app/remotecall/preflight.m` 目前只放行 24B156；
   需要新增 `offsets_24a446.h`（msgSend / task_threads / ipc_kmsg / exception 端口偏移）。
5. overlay：读通道打通后再跑 demo，`revealer_squircle.png`（400×400 描边版）已在包内。

---

## 8. 复现

```bash
# 1) 取内核缓存并解压（详见附录 A）
# 2) 派生地址
python3 tools/target_profile.py kernelcache.dec --machine iPhone14,2 --build 24A446 --templates resources

# 3) 构建（未签名）
xcodebuild -project demo/Demo.xcodeproj -target Demo -configuration Release \
  -sdk iphoneos ARCHS=arm64e ONLY_ACTIVE_ARCH=NO \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO build

# 4) 真机：点 layout probe，底部控制台看实时日志
#    结果落在 Documents/layout_probe.json、Documents/layout_probe.log、
#    Documents/probe_matrix.json、Documents/probe_<index>.log
```

扫描候选（`demo/app/remotecall/layout_probe.m` 的 `LPSinkCandidates`）：

```
235/236 m2 → 235/236 m1 → 237/238 m2 → 251/252 m2 → 87/88 m2 → 103/104 m2 → 235/236 m0
```

`m0` = 默认（冻结 + 精确恢复），`m1` = prime-only（不冻结），`m2` = 放宽恢复校验。
`probe_matrix.json` 记录进度，进程崩溃后下次启动自动跳过并记 `crashed`。

---


---

## 9. 2026-12-31 / 2027-01-01 追加结论

### 9.1 载体路由：A15 必须走 direct

`45be686` 把 A15 并入 24A446 的 compiler-clone 名单后，真机报：

```
zero64 did not reach the pinned post-store failure: loaded=0 handle=0
com.apple.appleneuralengine:59 ... Program load failed — bad program image (underlying=0x13)
```

clone 路线在 A15 上连 program handle 都拿不到。`transport.m` 已改为：`iPhone12,8` 保持 clone，
`iPhone14,2/14,3` 明确走 direct；direct 下 `KASLR PASS`、`KRW_API INIT ready capabilities=0xbff`。

### 9.2 8 组“平面 × 读模式 × 路由”扫描结果

| # | sink | mode | route | 结果 |
|---|---|---|---|---|
| 0 | 235/236 | 2 | clone | init 失败（bad program image, 0x13） |
| 1 | 235/236 | 2 | direct | init 成功，读失败 |
| 2 | 235/236 | 1 | direct | 读完成一次（`restore_verified=1`），随后 ANE `no memory`（53/und=1） |
| 3 | 237/238 | 2 | direct | 读失败 |
| 4 | 251/252 | 2 | direct | 读失败 |
| 5 | 87/88 | 2 | direct | 读失败 |
| 6 | 103/104 | 2 | direct | 读失败 |
| 7 | 235/236 | 0 | 默认(clone) | init 失败 |

第 2 组的 `KREAD RAW observed` 与 `baseline_low/high` 完全相等，即 ANE 没有写入 sink 槽。

### 9.3 bulk ack 槽 1..10 全失败

`from self test`：把主缓存指针写入 `ackControl + 0x18`，再用 flavor 5 / count 12 读回，
10 个候选槽全部 `observed 0x0`，`ack_ready=0`。

### 9.4 单一根因假设：A15 上 store 从未落地

支持该假设的证据链：

1. 所有 store 都报 `transport=post-store-reject`
2. 冻结后清零 gate 字，值不变（`0x1e2d5` → `0x2bf0a`，是活计数器）
3. restore 校验恒为 0，两次重试仍 0
4. 读的 `observed` 恒等于 `baseline`（sink 槽未被写）
5. ack 槽 10 个候选全部读回 0

即：读/写都建立在“ANE 把某个指针写进内核结构”这一步上，而这一步在 A15 被拒绝。
**平面号不是唯一变量**，所以继续扫参数不会得到新信息。

### 9.5 已从 kext 拿到的确定性事实

- 载体：`com.apple.driver.AppleH11ANEInterface`，fileset 内 vmaddr `0xfffffff007440260`
- 属性分派里 0x581 的比较在 `0xfffffff008a42954`（`cmp w23, #0x581`），分支目标 `0xfffffff008a42aa4`
- 该分支只做一件事：`str w22, [x26, #0x84]`，即 **plane ID 存进上下文 +0x84**
  （对比 iPhone19,2 的 `ane_planar_assignment_array_offset = 0x2c`，A15 是 `0x84`）
- 其后的消费端（把 plane ID 当索引用）尚未定位，这是下一步要反的部分

### 9.6 下一步（离线，不需要真机）

1. 从 `0xfffffff008a42aa4` 反向找 `[ctx+0x84]` 的读取点，确认 `0x84` 是数组基址还是单值
2. 找到把平面号当索引写入栈表/堆表的那段（漏洞点），算出索引 → 栈槽映射
3. 由映射反推：哪个平面号能命中消费者帧里的 x27（对应 `readSinkLowPlane`），
   以及消费端读取的计数来自哪个偏移（现在假设是 `aux + 0x48`）
4. 只有这三项确定后，read envelope 才有意义；bulk ack 只是它的下游症状

---


### 9.7 host_statistics64 flavor dump（真机，纯 userland）

```
flavor=1  count=6   有数据
flavor=2  count=15  有数据
flavor=3  count=4   004eb089 002f6faa 0418f91f 00000000   (bulk 主缓存，活的)
flavor=4  kr=0x5    KERN_FAILURE
flavor=5  count=12  00000000 x12                          (profile 的 ack，恒零)
flavor=6  count=12  0cda1259 00000074 6f9bbdb1 000002c ...(有数据)
flavor=7..15 kr=0x4 KERN_INVALID_ARGUMENT
```

结论：A13 profile 的 `bulkReadAckFlavor = 5` 在 A15 上指向一个空缓存；但改成 flavor 2/3/6 ×
slot 2/8 共 8 组后仍然全部 `observed 0x0`，说明**不是 flavor/槽位选错，而是写入根本没落地**。

### 9.8 A13 / A15 kext 差分

对 iPhone12,8 的 24A446 kernelcache 做了同样处理（成员 21,606,869 B → 66,879,488 B）后比较：

| 项 | A13 | A15 |
|---|---|---|
| `__TEXT_EXEC` 大小 | `0x14b128` | `0x14b128` |
| `cmp w23,#0x581` 相对偏移 | `0x1397a4` | `0x1397a4` |
| `__TEXT` 差异 | — | 117 B |
| `__TEXT_EXEC` 差异 | — | 124,530 B（9.18%），**无 >=32 字节的连续差异段** |

差异是分散的单点（立即数/偏移），说明同一份源码按芯片做了特化，而不是逻辑不同。
因此平面号语义应当一致，`235/236` 本身不是问题；问题在“写不落地”。

### 9.9 当前判断边界

- 参数维度（plane 5 组、read mode 3 种、route 2 条、ack flavor/slot 8 组）已全部试过，无解
- 继续在真机上试参数不会产生新信息
- 要走通只有两条路：
  1. 逐函数对齐 A13/A15 的 `__TEXT_EXEC` 差异，找出被特化掉的那处（离线、耗时）
  2. 放弃 bulk/ANE 写路径，改用不需要内核写的方案实现 overlay 目标

---


---

## 10. 2027-01-02 整体审计：源码与证据对齐

本次审计发现代码、profile 宣告与文档存在脱节，已修正：

1. **公开读写 API 未按实测拦截**：profile `.capabilities` 保留引擎初始化所需位（`ArbitraryMappedWrite`
   驱动 `krw_init` 的 `EXACT_SCRATCH` 准备分支，见 `krw.m:2157`，去掉会改变初始化路径），
   但 `krw_api.m` 对 A15 的公开读写/bulk/probe 共 9 个入口加 `KRWPublicIOSystemIsA15()` 门闸，
   默认返回 `KRWStatusNotReady`；门闸放在 `@try` 内确保 `@finally` 解锁。
   做实验时在 `Documents/enable_a15_krw_io` 写 `1` 可临时解锁。
2. **`do it` 走 Duo x1 路线且启动无用 worker**：A15 RemoteCall 表 `allproc == 0` 关闭，
   `demo_run.m` 现提前失败并在 `Documents/Demo.log` 记录原因；`preflight.m` 错误文案更正为精确机型。
3. **`layout_probe.m` 失去只读属性**：此前塞入的 write-readback 实验（`krw_kwrite64_exact`）违反了
   `demo/tests/audit_static.py` 的只读断言（仓库该审计一度 exit 1）。
   现已移除该实验（仅保留在已交付的 `Terminus-Demo-A15-24A446-writeback.ipa` 中），文件恢复纯只读，
   `demo/tests/audit_static.py` 回到 `PASS`。
4. **self test 未清覆盖参数**：同一进程跑过 sweep 后点 self test 会带着 override 运行，
   与“按 profile 原配置测试”矛盾；现先清零全部 `krw_probe_override_*` 再跑。
5. **文档过时**（已同步修正 4 中关于 self test 的描述：默认被 A15 门闸拦下）：`BUILD.md` 旧版写“首次点 RUN TESTS（不在 demo App 中）”“未验证 235/236 直接跑 demo”等，
   已重写为当前真实状态、四个按钮的行为、CI 双 job 与能力位收敛说明；`.layout.md` 里过时的
   scratch gate 描述同步改为包含性检查；`tools/readme.md` 补记 `a15_offsets.py` / `a15_derive.py`。
6. **审计断言加固**：`demo/tests/audit_static.py` 新增断言——A15 两行 profile 在读写打通前不得宣告
   `ArbitraryMappedRead` / `ArbitraryMappedWrite` / `ExactRelayRestore`。

当前两套审计本机均通过：`tests/audit_static.py` → `PASS`，`demo/tests/audit_static.py` → `PASS`。
剩余硬阻塞不变：A15 上 store 未落地（写后读回实验包 `writeback.ipa` 的结果尚未回收确认）。

---

## 附录 A：只取 kernelcache 的 Range 流程

```
HEAD ipsw -> total
Range total-65536 .. total-1      -> EOCD / ZIP64 locator
Range cd_off .. cd_off+cd_size-1  -> central directory, 找 kernelcache.release.iphone14
Range member_off .. +csize        -> 21,104,112 B
inflate (raw deflate)             -> 21,124,088 B IM4P
lzfse_decode_buffer(bvx2)         -> 67,108,864 B fileset
```

## 附录 B：证据文件

`docs/a15-24a446/evidence/` 下按采集顺序保存了每次真机的
`layout_probe*.log`、`layout_probe*.json` 与 `probe_matrix*.json`（plist 格式）。
日志中的地址均带 slide `0x375dc000`。

---

## 9. 复核（离线，2026-12-28）

以下四条来自对同一份 fileset 的静态复核，不改动真机结论，但会影响下一步的判读。

### 9.1 `transport=post-store-reject` 不等于"写没落地"

`krw.m` 里这三条日志的标签是：

```objc
h12Completed ? @"loaded" : @"post-store-reject"
```

`h12Completed` 是**完成的形状判据**（`hwxCPUSubtype==3 && zeroMapCount==1 &&
!exceptionRaised && loaded && programHandle!=0 && numInputs==8 && numOutputs==1 &&
!loadError`）。标签为 `post-store-reject` 只说明"没达到 H12 的 8 入 1 出形状"，
随后还要过 `expectedFailResult:`：必须精确命中
`!loaded && handle==0 && domain=com.apple.appleneuralengine && code∈{53,59} &&
_ANEErrorUnderlyingStatus==1 && _ANEErrorLoadStage==4`。
两者都不满足时会 `fail(@"...did not reach the pinned post-store failure: loaded=… handle=…")`。

所以判读规则是：
- 日志里出现 `did not reach the pinned post-store failure` → 分支没命中，写必然没发生；
- 日志里只有 `post-store-reject` 且没有该失败 → 三元组命中，**设计上认为 store 已落地**，
  那么"值没变"就只能是落点错误，而不是写路径失效。

之前的 campaign 没有记录这三种情况的分野，因此"写路径在 A15 上语义不同"这个结论还不能算证据。

### 9.2 host_statistics64 缓存表的真实布局（静态解出）

`0xfffffff00acec0c8` 起、stride `0x28`、**共 16 个 slot**，每个 slot：

| 偏移 | 内容 |
|---|---|
| `+0x00 .. +0x17` | 启动时全 0（运行时写指针/计数字段） |
| `+0x18` | 8 字节带标签指针：低 32 位 = `VA − 0x7004000`，高位 `0x0050`/`0x0020` |
| `+0x20` | u32 count |

按 `VA = raw + 0x7004000` 还原，slot 1/2/7 与 profile 完全对得上
（`0xad7a650` / `0xad7a7f0` / `0xad7a8ec`）。**但 slot 8 的 count 也是 `0x0c`（12）**，
和 slot 2 一样，所以"用 flavor 5 / count 12 反查 ack 槽"这条路无法区分这两者。
另外文档里记的 slot 8 backing `0xfffffff00ad76900` 是漏了 delta：正确值是
`0x3d76900 + 0x7004000 = 0xfffffff00ad7a900`。slot 10 的 count 是 `0x11`（17），
tag 是 `0x0020`，是另一类槽。

### 9.3 §7.3 指认的 `0xfffffff008a42aa4` 不是 PlanarMap 入口

`AppleH11ANEInterface.__TEXT_EXEC` 里该地址是一段 **属性 setter 的 switch 分发**：
每 4 条一组 `bti j / cbz wN, … / str w22, [x26, #imm] / b …`，imm 覆盖
`0x38 0x40 0x44 0x4c 0x50 0x54 0x58 0x60 0x64 0x68 0x6c 0x74 0x78 0x84 0x88 0x8c
0x90 0x94 …`，并有 `ubfx x8, x23, #0x20, #8` 这类从 w23 拆字段的指令。
它是 `cmp w23, #0x581` 那条 dispatch 的一个 case body，不是"计划图处理入口"。
要找的是**解析器读取模型文件里目标地址的那个偏移**（现在 `zeroMapLayout.*MapFileOffsets[i] + 0x9c`
是 H12 的假设），得从文件解析侧反向找 `0x9c` 的读取者，而不是从 setter 侧找。

### 9.4 新增：载体形状全量日志

`krw.m` 的 `zero64 / write64_max / write64_exact` 三条日志现在追加
`loaded/exc/handle/in/out/err/und/stage`（`-[KRWContext modelShape:]`）。
下一次真机日志可以直接判定走的是哪个分支、ANE 到底返回了什么三元组，
不必再从"值有没有变"倒推。

## 10. host_statistics64 反汇编复核（A15 / 24A446）

从 `com.apple.kernel.__TEXT_EXEC` 的 `0xfffffff00a1f4870` 起反出整个 flavor 分发。
函数签名：`x25=?, x24=flavor, x21=&count, x23=&err1, x22=&err2`。

### 10.1 flavor → slot 映射（本 build 实测反汇编）

| flavor (`w24`) | slot (`w23`) | 判据 | 指令 |
|---|---|---|---|
| 1 | 3 | `count > 5` | `0xa1f4964` |
| 2 | 6 / 4 / 5 | `count > 0xe` → 6；`==0xe` → 4；否则 5 | `0xa1f49e8` |
| 3 | 7 | `count > 3` | `0xa1f492c` |
| 4 | **1** | `count > 0x17`，`count ≥ 0x69` 需额外权限，最后 clamp 到 `0x68` | `0xa1f4a24` |
| 5 | 2 | `count > 0xb` | `0xa1f4900` |
| 6 | 8 / 9 | `count > 0x19` → 9，否则 8 | `0xa1f49c0` |
| 7 | 10 | `count > 0x10` | `0xa1f4950` |

结论：

- `HOST_VM_INFO64`（flavor 4）→ **slot 1**，与 profile 的
  `hostVMInfo64ControlBase=0xfffffff00acec0f0` / `DataBase=0xfffffff00ad7a650` 一致。
  这个一致性以前来自 `target_profile.py` 的假设（`cache+0x28`），现在是反汇编证据。
- `bulkReadFlavor=3` → slot 7（count 4 ✓），`bulkReadAckFlavor=5` → slot 2（count 12 ✓）。
- **slot 8 是 flavor 6 的槽，不是 ack 的备选**。§5.2 里"候选 slot 8"这条线索可以划掉：
  它的 count 也是 12 只是巧合。

### 10.2 copyout 的源、长度与上限

```
a1f4af8  ldr  w9,  [x21]          ; 请求 count
a1f4afc  ldr  w10, [x8, #0x20]    ; entry->count
a1f4b04  csel w9, w9, w10, lo     ; min(请求, entry->count)
a1f4b0c  ubfiz x2, x9, #2, #32    ; 字节数 = count*4
a1f4b10  ldr  x1,  [x8, #0x18]    ; 源 = entry->pointer
a1f4b18  bl   #0xfffffff00aa40d30 ; memcpy
```

- 源就是 `entry+0x18`，**无 tag 校验、无掩码**（裸指针即可，不需要 `0x0050` 高位）。
- 单次调用长度上限 `min(请求, entry->count, 0x68) * 4 = 0x1a0` 字节。
- entry 布局：`+0x00` 时间戳、`+0x08` 游标、`+0x10` 上限、`+0x18` 指针、`+0x20` count，
  stride `0x28`，基址 `0xfffffff00acec0c8`。

### 10.3 "写不落地"这个结论站不住

`layout_probe_5.log` 里有 121 条 `... issued target=... transport=post-store-reject`，
而 `did not reach the pinned post-store failure` **一条都没有**。后者只有
`expectedFailResult:` 失败时才会经 `fail:` 打出（`FAIL id=...`），日志里只有两条 FAIL，
且都是**用读路径做校验**的结果：

```
FAIL ... bulk acknowledgement-cache redirect failed: acknowledgement cache observed 0x0 instead of 0xfffffff0423568ec
FAIL ... relay exact-restore verification failed
```

也就是说：121 次写全部命中了 pinned 三元组（`code∈{53,59}` + `und=1` + `stage=4`），
与参考 build 完全同构；"值没变"是用**坏掉的读路径**读回来判断的。

因此当前唯一被证实的事实是：**`entry+0x18` 从未被重定向**（`observed == baseline`）。
它既可能是写没落到 `+0x18`，也可能是写落了但被内核在 cache 刷新时写回。二者都需要一次
不依赖读路径的旁证才能区分——见 §10.4。

### 10.4 载体路线：A15 之前走错了分支

`transport.m` 的两个 predicate 原本按机型写死：

```objc
// 旧
return (iPhone12,1 && 24B156) || (iPhone12,3 && 24B156) ||
       (iPhone12,8 && (24A446 || 24B156));      // clone 路线
return iPhone12,8 && 24A446;                     // dialect 1.3.14 -> 1.3.13
```

但它们编码的是 **OS build 的属性**（"24A446 的 ANE 编译器 dialect 是 1.3.13"、
"预编译载体在 program create 被拒"），不是机型属性。A15 跑同一个 24A446，
却既没走 clone 路线、也没降 dialect，走的是 `direct` 预编译直载。

已改为 build-keyed 并纳入 `iPhone14,2/14,3`（保留显式机型列表，避免顺带改动
iPhone19,x 这条没有 24A446 证据的路径）。下一次真机日志里
`TRANSPORT_START ... mode=` 会直接说明走的哪条。
