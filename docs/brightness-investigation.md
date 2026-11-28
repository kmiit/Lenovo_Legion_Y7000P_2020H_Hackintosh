> 历史排查记录，记录中的实验代码和部署步骤已经撤下，不适用于当前版本。当前状态见 [BRIGHTNESS.md](../BRIGHTNESS.md)。

# Y7000P 2020 背光与启动排查（更新至 2026-10-31）

适用当前 BOE 内屏、Intel UHD 630、`0x3EA60005` framebuffer、Darwin 25.6.0。

## 当前状态：亮度与稳定性尚未解决

用户确认 Fn+F5/F6 已恢复正常。多次实际面板亮度测试均没有变化；第二轮后又发生桌面重启和卡死，因此不能把任何一轮描述为亮度或稳定性修复成功。

第三轮已撤回 `disable-agdc`、`framebuffer-camellia`，并将 `EnableWriteUnprotector = true`、`RebuildAppleMemoryMap = false` 恢复到第二轮之前。保留官方 Fn 驱动、禁用的旧亮度后台服务、禁用的 Y7000BL/Y7000Keys、禁用的无效 AppleBacklight 补丁、正确编码的 AirportItlwm 掩码与完整 panic 驱动列表。没有修改 SMBIOS。

第三轮曾临时部署 Acidanthera 官方 WhateverGreen 1.7.1 DEBUG，增加 `-wegdbg -igfxfbdump`，UUID 为 `0348376E-DEBF-304A-9C60-60836CC68560`，已在 10 月 24 日及 10 月 31 日较早的启动中确认加载。随后已用带快照检查的恢复脚本将仓库与实际启动 EFI 恢复为官方 1.7.1 RELEASE，移除上述两个诊断参数；发行版 UUID 为 `1EAB6DC3-887F-37A7-82BB-F86E987ED5A3`。10 月 31 日 14:00:50 的当前启动已确认加载 RELEASE，启动失败与亮度故障仍存在。恢复发行版不构成亮度或启动稳定性修复成功的证据。

## 新增崩溃证据

- EFI `panic-2026-10-23-164329.txt`：WindowServer 运行时反复进入 `vm_fault`，最终 double fault，启动约 65 秒。
- 系统 `Kernel-2026-10-24-004809.panic`：`pmap_recycle_page: page 0x140000000 is referenced`，启动约 71 秒，当时线程属于 ChatGPT。
- 排查期间再次重启，新增 `Kernel-2026-10-24-005630.panic`：同类错误指向 `0x140001000`，启动约 485 秒，发生在 `kernel_task` 的页回收线程。该次崩溃发生时仍运行第二轮配置；随后启动已经加载撤回 AGDC/Camellia 的配置，用户确认亮度仍旧冻结。

官方 XNU `pmap_recycle_page` 的检查说明这些页在被释放时仍存在映射。相邻物理页重复出现值得追查，但这些检测堆栈没有指出创建或遗留映射的驱动，也不能单凭当时的进程名称认定根因或认定 RAM 故障。不能将撤回 MAT 设置描述为已证明的根因修复。

已核对 BTVSCFix 的 `_cs_validate_page` 七参数声明与本机内核反汇编：本机确实使用七参数、无返回值接口。Lilu 旧版 page fallback 包装的声明不能直接用来认定本机 BTVSCFix ABI 错误。未因此修改蓝牙或声卡驱动。

第二轮登录采样只记录了第 0 与 2 秒，均为 `brightness = 128`、`linear-brightness = 34159`、`bklt = 65403`；显示与 framebuffer 电源状态没有在这两份样本中变化。它不能重建之后冻结的具体时刻。

## 本次改动

- 第一轮尝试 `framebuffer-camellia = <00000000>`，用户确认仍无效；第三轮已经移除。`enable-backlight-registers-fix` 仍启用。
- 第二轮增加 WhateverGreen 官方支持的 `disable-agdc = <01000000>`，针对登录阶段控制权变化进行隔离。用户反馈无效，第三轮已移除。
- `BrightnessKeys.kext` 恢复 Acidanthera 官方 1.0.3 RELEASE，移除自制计数器、计时去重、交替丢弃通知等改动。官方可执行文件 SHA-256：`74c5cbc2dbeba0aec76f53582c350d7d2b42dc93f23a81884f288805c7add662`。
- 禁用登录后台服务 `local.y7000.bright`、`local.y7000.bklt`，避免后台程序重复设置亮度或依赖改版驱动的 `StepAccum`。保留其文件供回退。
- `Y7000BL`、`Y7000Keys` 保持禁用。旧 `Y7000BL 1.1.10` 明确出现在修改注册表集合导致的 panic 堆栈中；后续版本使用未公开对象偏移和后台内核线程。后续堆损坏 panic 的堆栈只能确定内存已损坏，不能仅凭当时运行的进程断言写坏者。
- 禁用两个旧 AppleBacklight 补丁。虽然第一轮离线检查确认字节能匹配，但第二轮读取实际启动日志发现两者均为 `Not Found`：AppleBacklight 不在 Boot KC，而在稍后加载的 System KC 中。进一步反汇编发现标为“push bklt”的补丁实际修改 `buildFBPanelTable` 中的条件，并非向硬件发送背光请求。没有重新启用这些补丁或实验驱动。
- OpenCore 日志确认 `MAT support is 1`，第二轮据官方文档将 `EnableWriteUnprotector` 设为 `false`、`RebuildAppleMemoryMap` 设为 `true`，保留 `SyncRuntimePermissions = true`。用户反馈第二轮后连续重启或卡死，第三轮已撤回这两个修改；配置建议本身不构成根因证据。
- 设置 `PanicNoKextDump = false`，让后续 panic 保留驱动列表，便于确定早期失败原因。
- 官方校验器发现原有 AirportItlwm 补丁的 `Replace` 在 `ReplaceMask = 0` 的位置仍含非零位。清零这些被掩码忽略的替换位，保留原来的两秒启动延时；已验证对所有匹配输入的替换结果一致。

## 验证与限制

修复前通过系统 API 从 100% 调到 70% 再恢复，`brightness`、`linear-brightness` 和 `bklt` 数值均变化，用户确认屏幕实际没有变化。因此注册表数值变化不能作为硬件修复成功的证据。

当前系统 framebuffer 的 `hwSetBacklight` 确实先调用 `CamelliaBase::SetDPCDBacklight`，再通过 `WriteRegister32` 写 PWM；`0x3EA60005` 的初始化表默认 Camellia 版本为 3。WhateverGreen 支持通过 `framebuffer-camellia` 覆盖该字段。第一轮的这个假设没有解决用户观察到的问题。

第二轮启动时间为北京时间 2026-10-24 00:21:12。已确认官方 BrightnessKeys 加载、两个旧后台服务不运行、Y7000BL/Y7000Keys 不加载；用户确认 Fn 快捷键恢复。此时 `brightness = 768`、`linear-brightness = 56476`，但 `bklt` 保持最大值。随后直接发送 `bklt = 0.3`，等待约 8 秒再恢复，用户仍确认屏幕完全没有变化。因此滑块转发和更下层的面板控制均需要核实。

早期失败表现为苹果进度条前自动重启或停在日志页。连续数次 OpenCore 日志都完成驱动注入并到达 `EXITBS:START`，但成功的启动同样停在该日志位置；这一行本身不能区分失败与成功。早期检查时未找到新增 panic，第三轮已取得上文列出的新报告。

已检查 plist、所有启用的 ACPI/kext 文件路径、官方驱动校验和，以及限定范围的配置差异；SMBIOS、启动参数、声卡、蓝牙、Wi-Fi 实际补丁结果、键盘其他设置保留。第一轮未完成 ocvalidate 校验；第二轮已取得官方 `ocvalidate 1.0.8`，暂存配置、仓库配置与实际启动 EFI 配置均通过，结果为 `No issues found`。此校验确认配置合法，不等于确认亮度或概率性启动故障已修复。

重启后需检查：

1. 确认加载上述官方 RELEASE UUID，启动参数不再包含 `-wegdbg -igfxfbdump`，IGPU 中无 `framebuffer-camellia`、`disable-agdc`。
2. 登录后立即调节亮度，冻结后再调一次，让下述一次性只读采样器捕获冻结前后的标准亮度、AUX 模式及硬件等级。登录两分钟后采样自动结束。屏幕实际变化仍需用户确认；数值与日志变化不能单独作为通过依据。
3. 两个亮度后台服务不再运行，`BrightnessKeys` 不再发布 `StepAccum`。
4. 多次冷启动没有新增 panic；单次启动成功不足以证明概率性 panic 已消除。

本机部署前的完整启动 EFI、原配置和登录服务备份位于被 Git 忽略的 `build/brightness-repair-20261024/backup/`。该目录包含本机 SMBIOS，不要提交或分享。

第二轮的独立配置备份、修改前后配置、OpenCore 日志和显卡状态位于 `build/brightness-repair-20261024/round2-agdc-mat/`。该轮回退仅恢复配置，保留已经恢复的官方 Fn 驱动。目录同样含私有 SMBIOS，不要提交或分享。

第三轮的报告、官方源码、失败配置快照、回退基线和诊断部署记录位于 `build/brightness-repair-20261024/round3-crash-evidence/`。该目录也包含私有 SMBIOS，不要提交或分享。旧 `rollback-round2.py` 会同时恢复已经禁用的无效补丁和旧 Wi-Fi 掩码编码，故不适用于当前诊断部署。

下一次登录的一次性只读采样由 `capture-next-login.py` 执行：在第 0、5、20、60、120 秒保存精简背光/framebuffer 状态、官方平台表和最近的 WhateverGreen 日志。每次命令均有超时，结果保存为本目录内的 `capture-*/`。它不发送亮度请求，并在开始时删除自己的 LaunchAgent 文件，退出后不再运行。

`restore-release.py` 默认只核对文件，`--apply` 则在确认配置和驱动仍与本次快照一致后，恢复第三轮诊断前的 RELEASE 驱动与回退基线，保留正常 Fn 修复。脚本只忽略 FAT 上 macOS 自动生成的 `._*` 元数据文件；实际驱动与配置逐文件检查。已于 10 月 31 日执行恢复。

## 2026-10-31：取得硬件模式证据，PWM 模式测试无效

用户报告今天首次启动在滚动文字阶段自动重启，未出现苹果进度条；后一次启动时间为 13:17:26。EFI 的 05:16:41、05:17:19 两份 UTC 日志相隔约 37 秒，均走到 EXITBS；没有新的系统或 EFI panic 文件。这些信息不足以将本次早期重启与 10 月 24 日的 pmap panic 归为同一原因。配置及私有 SMBIOS 与第三轮诊断部署一致。

立即读取 dmesg 后，标准 brightness 请求已出现官方 WhateverGreen BLR 日志：频率请求 0x56ce，占空比请求 0x3efb，重标定为 0x4b93/0x682a。说明 hwSetBacklight/WriteRegister32 的 PWM 请求路径确实执行。即使 IODisplayParameters 的 bklt 仍为旧值，也不能据此断言请求没有到达显卡。统一日志未保存这些 IOLog 消息，早前的读取方式遗漏了它们。

通过系统 IOI2CInterface 的 DisplayPort Native 事务只读得到面板：

- 接收能力 0x000：`14 14 44 c1 00 00 01 c0 02 00 02 00 00 0b 80 00`，与先前 AGDCDiagnose 的内部端口一致。
- eDP 能力 0x700：`04 99 a7 04`，支持 PWM 与 AUX 亮度。
- 0x720 起：`00 0a 00 ff 08 08 08 00 80 00 02 a3 00 ff ff 03`。0x721=0x0a 的低两位为 2，即 DPCD/AUX 亮度模式，另保留 AUX 频率控制位；0x722/723=0x00ff。PWMGEN 位数及上下限均为 8，不能把驱动的 16 位比例值直接当作面板有效等级。

新增 `tools/y7dpcd.c` 默认只读。`--test-pwm` 仅接受已核实的 BOE EDID 09e5:08df、PWM 能力和 0..1024 亮度范围；临时将模式 0x0a 改为 0x08，只清除亮度控制模式位，再发送两档标准亮度请求，结束或 SIGINT/SIGTERM 后恢复原亮度及模式。首次测试模式读回正确并成功恢复，用户未看清实际变化，已按其要求延长重测。没有部署常驻服务或修改启动设置。

本次证据与原始配置备份位于被 Git 忽略的 `build/brightness-repair-20261031/`，含私有配置，不要提交或分享。

延长后的 PWM 模式测试，用户确认屏幕完全没有变化。不能把 AUX/PWM 模式不匹配直接认定为根因；已经恢复 0x0a，没有将 PWM 模式常驻。后续改为直接测试面板 AUX 亮度，严格检查 8 位有效范围及 16 位寄存器布局，测试后恢复原值。

直接 AUX 测试将 0x722/723 分别写为 0x0040、0x00e0，各保持 10 秒，均能准确读回，结束后成功恢复 0x00ff。用户确认实际屏幕完全没有变化，此路线同样未通过。系统显示信息确认仅连接 BOE 09e5:08df 内屏，1920×1080、144 Hz。

继续只读核对 Intel 专用 HDR AUX 能力：0x340=01，但 0x341/342=00，没有声明亮度 nits 控制或 SDR AUX 控制能力，未向该接口写入亮度。面板声明支持消隐期背光更新，因此另做一次有边界的测试：仅临时设置 0x720 bit7，重复两档 AUX 等级；读回均正确，用户仍确认完全没有变化。结束后读回确认 0x720=00、0x722/723=00ff，未常驻该功能。

用户确认 Windows 或 Linux 下能正常调节亮度。此信息支持继续追查 macOS 初始化及控制权切换，但不足以定位具体失效寄存器。没有因附属 NVIDIA USB 功能仍枚举而修改独显禁用逻辑，也没有因旧 panic 涉及音频启动而任意禁用声卡。

## 下一次登录的采样与当前恢复状态

`build/brightness-repair-20261031/capture-login-once.py` 曾作为 `local.y7000.brightness-evidence-once` 安装到当前用户 LaunchAgents，仅一次 Aqua 登录运行。它在运行开始时删除自己的匹配配置文件，先启动 `y7dpcd --observe 120`，前 20 秒约每 0.25 秒读一次 DPCD 0x720..723 及标准 brightness、linear-brightness、bklt，随后每秒读取，最长两分钟。每行写入后 fsync，减少异常重启时证据丢失；不设置亮度、不改变模式、不注入驱动。它已于 14:01:57 运行完成并删除启动项，结果位于 `login-20261031-140157/`。

两秒只读采样已验证可运行，C 工具通过 `-Wall -Wextra -Werror` 编译，包装脚本通过系统 Python 3.9 编译检查。启动前失败发生在登录采样器运行之前，仍需取得失败现场末尾文字；登录采样不能替代早期 panic 证据。

已核对恢复后的仓库和启动配置仍分别保留各自私有 SMBIOS、官方 Fn 修复、禁用的旧亮度驱动和后台服务。`build/brightness-repair-20261031/release-restored.json` 保存恢复后的配置及驱动校验值，配置快照仍留在忽略目录，不应提交。

## 2026-10-31 14 时后：发行版启动、NVMe 断言与更早的采样

恢复发行版后共有 6 份新的 EFI 启动日志，UTC 文件名依次为 05:56:30、05:57:09、05:58:15、05:59:01、05:59:43、06:00:38；最后一次进入当前系统。它们均结束于 EXITBS，均未保存新的 panic 文件。`failed-boots-kernel.log` 虽有 17,889 行，但实际时间从最后一次成功启动的 14:00:50 才开始，不能冒充前五次失败的日志。13:56 的 shutdown stall 只采样了关机第 2 秒后的一秒，不是 panic 报告。

本次登录采样取得 153 个样本：标准 brightness 在 0..1024、linear 在 0..65403 变化；bklt 始终 63171，DPCD 始终为 control=00、mode=0a、level=00ff。采样开始于开机约 67 秒，错过了最初能调光的阶段。这些值不能否定此前已经观察到的真实 PWM 写入调用，也不能证明硬件亮度变化。

用户提供失败屏幕上的 `AppleNVMe Assert failed: kIOReturnSuccess == (status) Exit ... IONVMeController.cpp`。当前成功启动在第 4 秒也记录了同文断言，行号 6115；之前还有行号 6066 的 `0 != data`、`ReleaseIDNode`。离线核对本机 Boot KC：

- 6066 对应 `IONVMeController::GetChipInfo` 读取 `IODeviceTree:/chosen` 的 `chip-id` 失败。
- 6115 对应 `CheckANSTagFifoWorkaround` 检查上面的返回状态失败；该路径打印后返回，不调用 panic。
- `_IONVMeDebugAssert` 在本机只打印日志。成功启动随后创建队列并输出 `Successfully initialized NVMe drive`。

因此不能把这条可恢复的日志当作已定位的 panic，也没有据此打二进制补丁屏蔽它。它不排除 NVMe 在其他位置发生问题。

只读 SMART 核查得到 Samsung MZVLB1T0HBLR-000L2、固件 3L1QEXF7，SMART Verified、CriticalWarning=0、温度 47°C、介质错误 0、累计错误日志计数 8790、非正常关机计数 243。进一步使用 macOS 原生 NVMe SMART 插件读取错误日志第 1 页，前 8 条均为空；这些当前数据不能回溯此前失败，也不能排除固件兼容性问题。NVMeFix 已加载，注册表 APST=false；没有再重复增加禁用 APST 的参数。

已新增 `tools/capture-early-boot.py`，并安装 root 所有的只读副本到 `/Library/Application Support/Y7000Diagnostics/`，配合同目录的 `y7dpcd`。`/Library/LaunchDaemons/local.y7000.early-evidence-once.plist` 仅下次启动运行：启动时核对并删除自己的 plist，最长采样 120 秒，不常驻、不改变亮度、模式、EFI 或 SIP，不主动重启。它在 framebuffer/AUX 尚未出现时重试，出现后立即采样，同时每 5 秒保存内核环形日志、保存有容量上限的实时内核日志和首尾显示状态。结果位于 `/Library/Logs/Y7000Diagnostics/boot-*/`，正常结束后转交当前用户读取。C 工具新增 epoch 与系统 uptime，便于准确判断第一份硬件样本距开机多久。

3 秒试运行已验证采样及退出；已校验安装副本的哈希、root 所有权与启动项无 KeepAlive。尚未重启，因此不能声称已经捕获冻结起点。LaunchDaemon 也只能从 launchd 运行后开始，早于它的失败仍需开机现场记录。

## 成熟方案的适用范围

通用方案仍是官方 WhateverGreen 的背光寄存器修复、标准 SSDT-PNLF 和官方 BrightnessKeys。本机目前已经采用这些核心组件；现有 PNLF 与公开同型号配置的 AML 指令主体一致，差别仅在编译器/校验头及 External 参数标记。

已核对公开的 [Morgan-Ruijie 同型号 EFI](https://github.com/Morgan-Ruijie/Hackintosh-Lenovo-LEGION-y7000p-2020H)：相同的 0x3EA60005、device-id 0x3EA6、背光寄存器修复；另有背光平滑器等差异，但没有本机面板调光成功的单独证据。没有复制其 SMBIOS、整份 EFI 或未经验证的补丁。

成熟的 [xiaoMGitHub 同系列项目](https://github.com/xiaoMGitHub/LEGION_Y7000Series_Hackintosh) 文档列出背光控制，并有较早系统的支持记录；其 [issue #254](https://github.com/xiaoMGitHub/LEGION_Y7000Series_Hackintosh/issues/254) 却记录了同款 Y7000P 2020H 在 macOS 13 上 Windows 能调、macOS 固定的同类症状。维护者的回复只建议软件控制，没有提供根治步骤。因此不能声称换到这一项目或降低系统版本必然解决，也不能将软件调暗当作硬件背光修复。

## 2026-10-31 14:32：已取得本次真正的 panic

用户再次报告 panic。EFI 新增 `panic-2026-10-31-063157.txt`，系统新增 `Kernel-2026-10-31-143227.panic`，两者为同一次崩溃。后者文件名是报告生成时间，不能直接当作实际崩溃时刻。OpenCore 下一次启动明确记录 `Saving 3423 byte panic log ... - Success`，因此 panic 保存功能已经生效。

本次错误为 `[kalloc.type.var4.16]: element modified after free`，内核运行约 17.924 秒。释放后的 16 字节对象前后两项为 `0x1`、`0x8040`，与 10 月 17 日 09:59、10 月 22 日 22:46 两份报告的损坏内容相同。检测发生在 `logd -> recvfrom -> soreceive -> kalloc_ext`，说明分配器发现内存已被修改；没有指出写坏内存的调用者，不能据此认定 logd、NVMe 或某个已加载驱动为根因。本次已确认正常使用官方 WhateverGreen RELEASE，Y7000BL/Y7000Keys 未加载。稳定性仍未解决。

已核对仓库和实际 EFI 的 `Misc/Debug`：`AppleDebug=true`、`ApplePanic=true`、`Target=67 (0x43)`；`keepsyms=1 debug=0x100` 也仍在使用。根据官方 OpenCore 配置文档，AppleDebug 保存 boot.efi 日志，ApplePanic 保存 panic 输出，Target 的文件位保存 OpenCore 日志；这些设置均不提供退出 UEFI Boot Services 后持续将 macOS 内核控制台写入 EFI 的能力。因此没有继续增加日志位或调整启动 Quirks。早期连续输出需使用受支持的内核串口/调试通道；用户态采集器只能覆盖自身启动之后，异常重启也可能丢失尚未落盘的消息。

一次性采集器已在随后成功的启动中完成，自行删除启动项，结果为 `/Library/Logs/Y7000Diagnostics/boot-0s6a_gvb/`。第一份面板样本的 C 系统 uptime 为 19.322 秒，比以前约 67 秒更早，但不是前一次失败的日志。153 个样本中标准亮度多次变化，DPCD 的 control=00、mode=0a、level=00ff 不变；bklt 初始化为 56476 后保持该值。这些数值仍不能证明屏幕实际亮度变化，也不能从中确定冻结的硬件原因。

原始两份 panic、前后两次 EFI 启动日志、成功启动的完整采样及校验摘要已复制到忽略目录 `build/brightness-repair-20261031/panic-1432-evidence/`。原文件保留；采样含私有系统日志，不要提交或公开。本轮没有修改 EFI，没有重新部署采样器或重启电脑。
