# RTX 2060 USB-C / HDMI 外接显示器与热插拔修复记录

适用机型：Lenovo Legion Y7000P 2020H（i7-10750H / UHD 630 + RTX 2060 Mobile `10de:1f15` / macOS 26.7.1 `25G241` / `nvidia-macos-driver v3.1`）。

## 硬件拓扑

- 内置 eDP 面板接在 **Intel UHD 630**。
- **USB-C（DP Alt Mode，C-C 直连）** 与 **HDMI** 均直连 **RTX 2060**（NVKMS 映射为 `display 0x100 / connector 0x1` 与 `display 0x400 / connector 0x3`）。
- USB-C PD 控制器（Cypress CCG4）在硬件层自主完成 DP Alt Mode 协商，热插拔时 NVKMS 会直接发出原生 `NVKMS_EVENT_TYPE_DPY_CHANGED` 事件，不需要轮询。

## 根因分析

1. **Aux KC 被清空（导致驱动完全未加载）**
   - 开启 SIP Kext Signing 后 `syspolicyd` 拦截未签名的 NullMoth kext，`kernelmanagerd` 会用仅含 Apple/HighPoint 驱动的小体积镜像覆盖 `/Library/KernelCollections/AuxiliaryKernelExtensions.kc`。
   - 需要用 `kmutil create -n aux ... --repository /Library/Extensions` 重建包含全部 5 个 NullMoth kext 的 Aux KC。
2. **上游 `nvfbhotplugpoll` 音频属性重发风暴**
   - 原版 `NVRMFB` 在 `hotplugFire()` 末尾无条件对所有在线 framebuffer 调用 `publishDisplayAudioProperties()`，触发 `clearDisplayAudioProperties()` → `audioFire()` 重新计算并认为状态变化 → 每次轮询都发 `notifyConnectionChanged(0)`，导致 `WindowServer` 反复全量重建 131 个显示模式（卡死或黑屏）。
   - 修复：移除 `nvfbhotplugpoll`，并在补丁中将重发音频属性限定为拓扑实际变更时（`added || nnotify || nrelight`）。
3. **未插外屏开机后热插拔无法点亮 & 跨口切换（USB-C ↔ HDMI）失败**
   - 原版 `NVRMFB` 在开机检测到 0 台外接显示器时 `kapiInit()` 直接返回 `false`，`NVRM::autoGo` 退出且不武装 `NVAccel`/`NVRMAGDC`，`WindowServer` 启动时未打开任何 `NVRMFramebuffer`，事后热插拔无法被 `WindowServer` 接管。
   - 在 256 MB BAR1 机型上，先插 USB-C 再换插 HDMI 时，原版试图新建 `fb1` 并再申请 32.4 MB BAR1 扫描缓冲，因 BAR1 已被 `fb0` 和桌面 surface 占满而重试 45 秒后失败；且原版 `start()` 失败时未清理 `gFBs[1]`，同时把 `0x400` 留在 `gDpy[1]` 中导致后续热插拔被 `known` 分支永久忽略。
   - 修复（`nvfboffline=1`）：
     - 未插外屏开机时，`fb0` 以离线态（`fDpyLost = true`，无幽灵屏、不关闭核显控制台、不提交空 modeset）启动并预留 4K（32.4 MB BAR1）缓冲，使 `NVAccel`、`NVRMAGDC` 与 `WindowServer` 在开机时完成管线初始化。
     - 运行时插入 USB-C 或 HDMI（无论首次热插拔还是拔掉后换插另一接口），直接复用已打开的离线 `fb0` 和已有 BAR1 缓冲，经 `activateBoundDisplay()` 创建目标分辨率 surface 并点亮后发送 `notifyConnectionChanged(500)`。
     - 修复 `start()` 失败时清理 `gFBs[fIndex]`，并在睡眠唤醒发现显示器已断开时清除 `fHeadSlept`，避免唤醒后阻塞热插拔。
4. **镜像模式下画面滞后 1 帧**
   - 256 MB BAR1 + 双显卡环境下，`NVRM` 默认关闭零拷贝扫描输出（`debug.nvaccel_iop_flip=0`），走 CPU copy 路径时频繁触发 `nvaccel_iop_copy_skip` 丢帧。
   - 修复（`nvflip=1`）：在 `NVAccel.kext` 初始化 `nvaccelInstallSysctl()` 时解析 `nvflip=1` 直接开启 `gIopFlip = 1`（零后台服务）。未由 NVIDIA 渲染的核显帧会自动安全回退到 copy 路径（`nvaccel_iop_flip_unwritten`），不会黑屏。

## 最终验证配置

- `boot-args` 关键参数：
  `nvfb=1 nvaccel=1 -nvkmsnosmooth nmxaudio=0 nvrmsettle=0 -nvrmnobootscreen nvfbheads=2 nvagdcheads=1 nvfboffline=1 nvflip=1`
- 补丁文件：[kext/NVRMFB/nvrmfb-offline-hotplug.patch](../kext/NVRMFB/nvrmfb-offline-hotplug.patch)
- 安装脚本：[scripts/install_nv_display_patch.sh](../scripts/install_nv_display_patch.sh)

### 实机验证结果

- 不插外屏开机：正常进桌面，系统设置无幽灵屏。
- 进桌面后热插拔 USB-C（Philips 279M1RV 4K@120Hz）与 HDMI：均可自动识别并点亮，跨口切换正常。
- 镜像模式终端输入流畅，零拷贝扫描输出自动生效，无任何后台服务。
