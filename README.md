# Lenovo Legion Y7000P 2020H Hackintosh

适用于联想拯救者 **Y7000P 2020H**（i7-10750H / UHD 630 + RTX 2060 Mobile / Intel AX201 / I2C 触摸板）的 OpenCore 源码、构建脚本与工具集合。

> 预编译的 `EFI/`（不含私有 SMBIOS）在 **GitHub Releases** 中发布，不纳入 Git 仓库跟踪。

## 目录结构

- `ACPI/`：全部 ACPI `.dsl` 源码（与 Release `EFI/OC/ACPI/*.aml` 对应）。
- `config/`：公开无私有 SMBIOS 的 OpenCore `config.plist` 模板。
- `drivers/`：UEFI 驱动源码（`bdprochot.c`，清除 BD PROCHOT 导致的 800 MHz 锁频）。
- `kext/`：自定义内核扩展与补丁源码（`BTVSCFix`、`IntelBTUSBName`、`NVMeFix` APST UAF 修复补丁、`VoodooPS2Keyboard` 2.3.7 Num Lock 补丁、`NVRMFB`/`NVAccel` 离线启动热插拔与零拷贝扫描补丁）。
- `tools/`：用户态辅助工具（`pwrbutton` 电源键息屏/锁屏）。
- `scripts/build-efi.py`：校验 Release `EFI` 模板、脱离私有文件构建公开 EFI（`--public`）或合并个人 SMBIOS（`--auto-rom`）。
- `scripts/ci-build-efi.py` & `scripts/ci-build-nv-kexts.sh`：GitHub Actions CI 全量从源码与上游固定版本构建公开 Release 产物。
- `scripts/install_nv_display_patch.sh`：备份原版并安装打过补丁的 `NVRMFB.kext` + `NVAccel.kext`、重建 Aux KC 并原地更新 EFI `boot-args`。
- `.github/workflows/ci-release.yml`：GitHub Actions 自动构建、校验与 Release 发布工作流。
- `tests/`：`build-efi.py` 单元测试。

## 快速安装

### 1. 下载 Release EFI

从 GitHub Releases 下载最新压缩包并解压，使 `EFI/` 位于仓库根目录（或任意目录，后续通过 `--efi` 指定）。

### 2. 脱离私有文件直接构建（供 GitHub 发布或直接引导）

无需任何 `../private/smbios.plist` 私有文件即可构建可公开分发的 Release EFI（私有 SMBIOS 字段全部留空，仍可直接引导进 macOS；仅 iMessage / FaceTime / iCloud 需要用户后续自行填入三码）：

```sh
# 仅校验 EFI 模板与 config.plist（可选 --ocvalidate 指定匹配版本的 ocvalidate）
python3 scripts/build-efi.py --check --efi ./EFI --ocvalidate /path/to/ocvalidate

# 脱离私有文件构建干净的公开 Release EFI（默认输出到 build/release/EFI，可用 --output 指定）
python3 scripts/build-efi.py --public --efi ./EFI --ocvalidate /path/to/ocvalidate
```

### 3. （可选）合并个人 SMBIOS（支持自动读取本机网卡 MAC）

如需启用 Apple 服务（iMessage / FaceTime / iCloud），在仓库**外部**创建 `../private/smbios.plist`（可使用 `GenSMBIOS` 按 `MacBookPro16,1` 生成，切勿提交到仓库）：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>SystemProductName</key>
    <string>MacBookPro16,1</string>
    <key>SystemSerialNumber</key>
    <string>YOUR_SERIAL</string>
    <key>MLB</key>
    <string>YOUR_MLB</string>
    <key>SystemUUID</key>
    <string>YOUR_UUID</string>
    <!-- ROM 可省略：传 --auto-rom 时会自动读取本机 en0/en1 MAC（读取失败则生成固定本地单播 MAC） -->
</dict>
</plist>
```

```sh
# 合并私有 SMBIOS 并自动动态填充 ROM（输出到 build/EFI）
python3 scripts/build-efi.py --auto-rom --efi ./EFI --ocvalidate /path/to/ocvalidate
```

脚本在临时目录完成合并和校验后才会原子替换输出目录，不会修改原模板或自动写入引导分区。

### 4. 部署到引导分区

将生成的 `build/EFI` 复制到启动盘的 ESP 分区（覆盖原有 `EFI` 目录，操作前请先备份原 EFI），重启即可引导。

> **注意**：`build/EFI` 包含本机序列号等私有信息，不要上传或分享。

## RTX 2060 独显驱动（可选）

当前 Release EFI 默认开启独显并已适配 `nvidia-macos-driver v3.1`（含快速启动参数、板载声卡防抢占配置，以及外接显示器热插拔/零拷贝参数 `nvfbheads=2 nvagdcheads=1 nvfboffline=1 nvflip=1`）：

1. 先使用本 EFI 引导进入 macOS，确认系统已识别 RTX 2060（`10de:1f15`）。
2. 下载官方 `nvidia-macos-driver v3.1` 安装包并运行 `sudo ./install.sh`，完成后重启。
3. **未插外屏开机 + USB-C / HDMI 热插拔 & 镜像零拷贝（可选增强，无后台服务）**：
   - 补丁源码见 `kext/NVRMFB/nvrmfb-offline-hotplug.patch`（基于 `nvidia-macos-driver v3.1`）：
     - `nvfboffline=1`：未插外屏开机时让 `fb0` 以离线状态启动并预留 4K（32.4 MB BAR1）扫描缓冲，进入桌面后热插拔 USB-C / HDMI 或跨口切换均可直接复用 `fb0` 点亮；同时修复上游 `hotplugFire` 无条件重发音频属性导致的重枚举风暴及 `fb1` 启动失败泄漏槽位的问题。
     - `nvflip=1`：在 `NVAccel.kext` 内核初始化时原生开启零拷贝 VRAM 扫描输出（`debug.nvaccel_iop_flip=1`），消除 256 MB BAR1 + 双显卡镜像模式下因 copy-path `copy_skip` 造成的滞后 1 帧问题，无需任何后台服务。
   - 编译并安装后执行 `sudo bash scripts/install_nv_display_patch.sh` 即可备份原版 kext、安装补丁 kext、重建 Aux KC 并同步 EFI 配置；详见 [docs/nvidia-usbc-hotplug.md](docs/nvidia-usbc-hotplug.md)。
4. 如需开启 NVIDIA HDMI/DP 音频，将 `config.plist` `boot-args` 中的 `nmxaudio=0` 改为 `nmxaudio=2`。
5. 如需切换回纯核显模式：编译 `ACPI/SSDT-dGPU-Off.dsl` 放入 `EFI/OC/ACPI/` 并在 `config.plist` 中启用，同时在 `boot-args` 中加回 `-wegnoegpu`。

## 源码编译与辅助工具安装（可选）

Release EFI 已内置编译好的 `.aml`、`BdProchot.efi`、`BTVSCFix.kext`、`VoodooPS2Keyboard.kext` 与 `SimpleHDA.kext`。如需自行重新编译或安装用户态工具：

### 编译 ACPI

```sh
iasl -tc ACPI/SSDT-*.dsl
```

将需要的 `.aml` 复制到 `EFI/OC/ACPI/`。

### 安装电源键工具（短按息屏锁屏）

```sh
mkdir -p "$HOME/Library/Application Support/pwrbutton"
clang -O2 -framework CoreFoundation -framework IOKit \
  tools/pwrbutton/pwrbutton.c \
  -o "$HOME/Library/Application Support/pwrbutton/pwrbutton"

sed "s|/Users/kmiit|$HOME|g" tools/pwrbutton/local.pwrbutton.plist \
  > "$HOME/Library/LaunchAgents/local.pwrbutton.plist"
launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/local.pwrbutton.plist"
```

### 小键盘 Num Lock 说明

Num Lock 切换、指示灯控制以及小键盘数字/导航键映射已由 Release EFI 中打过补丁的 `VoodooPS2Keyboard.kext`（补丁见 `kext/VoodooPS2Keyboard/y7000p-numlock-ite8910.patch`）在内核态直接挂钩 `ITE Device(8910)` HID 报告实现，开箱即用，**无需安装用户态工具或开启辅助功能权限**。

如需基于上游 VoodooPS2 `2.3.7` 重新构建该补丁：

```sh
git apply kext/VoodooPS2Keyboard/y7000p-numlock-ite8910.patch
```

## 运行测试

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
```

关于背光曲线与历史排查说明，可参阅 [BRIGHTNESS.md](BRIGHTNESS.md)。
