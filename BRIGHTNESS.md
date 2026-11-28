# 背光当前状态

按用户要求，2026-10-31 已移除自制背光修复代码，并恢复标准驱动配置。

- 删除 `Y7000BL` 源码、kext 及 OpenCore 注入条目。
- 删除亮度同步后台程序、AUX/PWM 测试程序和一次性背光采集脚本。
- 删除两条 AppleBacklight 二进制补丁及 `enable-backlight-registers-fix` 覆盖。
- 按用户要求保留原有 F19 亮度曲线（`applbkl-name`、`applbkl-data`）。
- 保留标准 SSDT-PNLF、官方 WhateverGreen 和 BrightnessKeys；保留已有 Fn 键修复。

亮度冻结和概率性 panic 尚未解决，删除实验代码不能视为已经修复。最新 panic 在开机约 18 秒检测到释放后内存被修改，没有定位写坏内存的调用者。

[历史排查记录](docs/brightness-investigation.md) 仅供参考。旧源码、修改前的仓库 EFI、实际启动 EFI、已安装程序和日志保存在忽略目录 `build/`，含私有资料，不要提交或公开。
