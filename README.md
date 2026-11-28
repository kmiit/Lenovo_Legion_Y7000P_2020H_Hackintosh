# Lenovo Legion Y7000P 2020H Hackintosh

适用于联想拯救者 **Y7000P 2020H**（i7-10750H / UHD 630 + RTX 2060 Mobile / Intel AX201 / I2C 触摸板）的 OpenCore 源码、构建脚本与工具集合。

> 预编译的 `EFI/`（不含私有 SMBIOS）在 **GitHub Releases** 中发布，不纳入 Git 仓库跟踪。

## 目录结构

- `ACPI/`：全部 ACPI `.dsl` 源码（与 Release `EFI/OC/ACPI/*.aml` 对应）。
- `drivers/`：UEFI 驱动源码（`bdprochot.c`，清除 BD PROCHOT 导致的 800 MHz 锁频）。
- `kext/`：自定义内核扩展与补丁源码（`BTVSCFix` 蓝牙初始化修复、`VoodooPS2Keyboard` 2.3.7 定制补丁——内核态实现 ITE 8910 键盘 Num Lock 指示灯与小键盘数字/导航切换）。
- `tools/`：用户态辅助工具（`pwrbutton` 电源键息屏/锁屏）。
- `scripts/build-efi.py`：校验 Release `EFI` 模板、合并私有 SMBIOS 并生成独立 `build/EFI`。
- `tests/`：`build-efi.py` 单元测试。

## 快速安装

### 1. 下载 Release EFI

从 GitHub Releases 下载最新压缩包并解压，使 `EFI/` 位于仓库根目录（或任意目录，后续通过 `--efi` 指定）。

### 2. 准备私有 SMBIOS

在仓库**外部**创建 `../private/smbios.plist`（可使用 `GenSMBIOS` 按 `MacBookPro16,1` 生成，切勿提交到仓库）：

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
    <key>ROM</key>
    <data>AQIDBAUG</data> <!-- 6 字节本机网卡 MAC 地址的 Base64 -->
</dict>
</plist>
```

### 3. 校验并构建 EFI

```sh
# 仅校验 EFI 模板与 config.plist（可选 --ocvalidate 指定匹配版本的 ocvalidate）
python3 scripts/build-efi.py --check --efi ./EFI --ocvalidate /path/to/ocvalidate

# 合并私有 SMBIOS 并输出到 build/EFI（默认读取 ../private/smbios.plist，可用 --smbios 指定）
python3 scripts/build-efi.py --efi ./EFI --ocvalidate /path/to/ocvalidate
```

脚本在临时目录完成合并和校验后才会原子替换 `build/EFI`，不会修改原模板或自动写入引导分区。

### 4. 部署到引导分区

将生成的 `build/EFI` 复制到启动盘的 ESP 分区（覆盖原有 `EFI` 目录，操作前请先备份原 EFI），重启即可引导。

> **注意**：`build/EFI` 包含本机序列号等私有信息，不要上传或分享。

## RTX 2060 独显驱动（可选）

当前 Release EFI 默认开启独显并已适配 `nvidia-macos-driver v3.1`（含快速启动参数与板载声卡防抢占配置）：

1. 先使用本 EFI 引导进入 macOS，确认系统已识别 RTX 2060（`10de:1f15`）。
2. 下载官方 `nvidia-macos-driver v3.1` 安装包并运行 `sudo ./install.sh`，完成后重启。
3. 如需开启 NVIDIA HDMI/DP 音频，将 `config.plist` `boot-args` 中的 `nmxaudio=0` 改为 `nmxaudio=2`。
4. 如需切换回纯核显模式：编译 `ACPI/SSDT-dGPU-Off.dsl` 放入 `EFI/OC/ACPI/` 并在 `config.plist` 中启用，同时在 `boot-args` 中加回 `-wegnoegpu`。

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
