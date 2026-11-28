# 开机稳定性、花屏与纯 kext 电源键排查记录（2026-11-28）

## 1. 开机概率性 `kalloc.16` UAF Panic 根因与修复（`NVMeFix`）

### 现象
自 2026-10-17 起（10-17、10-22、10-31、11-28），无论是内置盘还是 U 盘引导，开机 12–22 秒均概率性触发同一内核崩溃：
- `[kalloc.type.var*.16]: element modified after free (off:0, val:0x0000000000000001, sz:16)`，损坏内容 `0: 0x1, 8: 0x8040`；
- 或 `[kalloc.type.var*.16]: element modified after free (off:8, val:0x0000000000000002, sz:16)`，损坏内容 `8: 0x2`。

### 根因
反汇编 `NVMeFix.kext` 1.1.3（`REL-113-2025-07-07`）并核对上游源码 `NVMeFix/nvme_pm.cpp`（2020 年提交 `cbebc4cf` 重构遗留）：
1. 本机三星 PM981a（`MZVLB1T0HBLR-000L2`）配置了 `ps-max-latency-us = 0` 禁用 APST，`NVMeFix` 因此进入 `PM::initActivePM()`。
2. `initActivePM()` 统计了可用电源状态数 `op`（本机为 3），但遗漏赋值 `entry.nstates = 1 + op;`，导致 `entry.nstates` 保持 `0`。
3. 随后执行 `new IOPMPowerState[0]`，XNU 分配 16 字节 `kalloc.type.var*.16` 槽位，但循环写入 4 × 96 = 384 字节 `IOPMPowerState`（含 `version = 1`、`capabilityFlags = 0x8040`、`inputPowerRequirement = 2`），直接踩穿相邻 23 个 16 字节内核堆空闲槽，并在 `registerPowerDriver(..., 0)` 失败后释放。

### 修复
已在 fork `kmiit/NVMeFix`（本地提交 `9167d10`）的 `NVMeFix/nvme_pm.cpp` 修复：
- 在 `PM::initActivePM()` 中补回 `entry.nstates = 1 + op;` 并校验 `ctrl->npss <= 31`、`fail:` 路径重置 `entry.nstates = 0`；
- 补齐 `entry.pm` 分配失败判空与 `NVMePMProxy::setPowerState()` 的 `powerStateOrdinal >= entry->nstates` 边界保护。

编译 `NVMeFix.kext` 1.1.4 替换后，内置盘连续启动均零 panic。

---

## 2. 双显卡共存时开机苹果 Logo 瞬时花屏（`gfxrst=3`）

### 原因
`nvidia-macos-driver` 与 `WhateverGreen` 共存时不能使用默认 `gfxrst=2`（`WhateverGreen` 通过 `_memcpy` 拷贝 UEFI 开机画面，会在 `NVRMFB` 打开时读到已释放地址引发 `IOFramebuffer::postOpen` panic）。使用 `gfxrst=4` 会完全关闭 `WhateverGreen` 的帧缓冲重置，导致核显接管瞬间显存残留数据闪花。

### 结论
反汇编 `WhateverGreen.kext`（`0x10c35`–`0x10e57`）确认：**`gfxrst=3`** 完全跳过 `_memcpy`（与 `nvidia-macos-driver` 兼容无 panic），改为调用 `_memset(fb, 0, size)` 将帧缓冲清黑。实测将 `boot-args` 中的 `gfxrst=4` 改为 `gfxrst=3` 后，花屏消除为干净清黑过渡。

---

## 3. 纯 kext 电源键（`PwrButtonFix.kext`）实验结论

### 实验过程
1. **第一版（继承 `IOHIDEventService`）**：使用旧版 `MacKernelSDK` 编译的 `sizeof(IOHIDEventService)` 与 macOS 26.7.1 内核 ABI 不一致，不可取。
2. **第二版（继承 ABI 稳定的 `IOHIKeyboard`，与 `BrightnessKeys` 一致）**：
   - 加载稳定、330/330 符号匹配，通过 `PWRB`（`PNP0C0C`）`gIOGeneralInterest` 接收 `kIOACPIMessageDeviceNotification`（`0x80`），并通过 `IODisplayWrangler` 的 `getPowerState()` 与 `gIOGeneralInterest`（`kIOMessageDeviceWillPowerOff` / `kIOMessageDeviceHasPoweredOn`）追踪屏幕状态。
   - **发送 `Control + Shift + Eject`**：内核 `IOHIDSystem` 在 0ms 内直接将 `IODisplayWrangler` 切至 `ps 1`，绕过了 `WindowServer` 的黑场 Gamma 淡出（日志报 `Fallback GPU Display Pipe transaction submission failed`）；唤醒时 `WindowServer` 漏掉恢复 513 点 Gamma 曲线（`Setting gamma ramp of 513 points`），导致背光点亮但画面全黑。
   - **发送 `Control + Shift + Power`**：触发 `WindowServer` `specialkey` 状态机异常（`Terminating special key mode actions because modifiers no longer match`），唤醒时原生 `AppleACPIButton` 的 `Power KeyUp` 会导致 `WindowServer` 10ms 后再次调用 `DW forceIdle` 将屏幕打回熄屏。

### 结论
在 macOS 26.7.1 + Intel CFL 核显下，内核态注入 `Control + Shift + Eject/Power` 均无法等价替代用户态 `pmset displaysleepnow`（后者通过私有接口 `_SLSDisplayManagerRequestDisplaysIdle` 通知 `WindowServer` 规范完成 129ms Gamma 淡出并在唤醒时完整恢复 513 点 Gamma）。

因此放弃独立 `PwrButtonFix.kext`，继续保留用户态 [tools/pwrbutton/pwrbutton.c](../tools/pwrbutton/pwrbutton.c) + `local.pwrbutton` LaunchAgent（实测熄屏锁屏与唤醒均 100% 正常）。
