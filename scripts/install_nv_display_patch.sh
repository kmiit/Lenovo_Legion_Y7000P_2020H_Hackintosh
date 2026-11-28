#!/bin/bash
# Install patched NVRMFB.kext (nvfboffline=1 hot-plug) + NVAccel.kext (nvflip=1 zero-copy flip)
# No background daemon / LaunchDaemon needed!
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "Please run with sudo: sudo bash $0"
    exit 1
fi

REPO="/Users/kmiit/prj/mackintosh_priv/Lenovo_Legion_Y7000P_2020H_Hackintosh"
OUT="$REPO/build/nvrmfb-offline"
EFI_CFG="$REPO/build/EFI/OC/config.plist"

[ -d "$OUT/NVRMFB.kext" ] || { echo "Missing $OUT/NVRMFB.kext"; exit 1; }
[ -d "$OUT/NVAccel.kext" ] || { echo "Missing $OUT/NVAccel.kext"; exit 1; }
[ -f "$EFI_CFG" ] || { echo "Missing $EFI_CFG"; exit 1; }

# Clean up any old local.nvflip LaunchDaemon if present
if [ -f /Library/LaunchDaemons/local.nvflip.plist ]; then
    launchctl bootout system/local.nvflip 2>/dev/null || true
    rm -f /Library/LaunchDaemons/local.nvflip.plist /Library/NullMoth/nvflip.sh
fi

echo "=== 1/3 Backup stock kexts & install patched NVRMFB.kext + NVAccel.kext ==="
mkdir -p /Library/NullMoth
for k in NVRMFB.kext NVAccel.kext; do
    if [ ! -d "/Library/NullMoth/${k}.stock" ] && [ -d "/Library/Extensions/$k" ]; then
        cp -R "/Library/Extensions/$k" "/Library/NullMoth/${k}.stock"
        echo "Backed up stock $k -> /Library/NullMoth/${k}.stock"
    fi
    rm -rf "/Library/Extensions/$k"
    cp -R "$OUT/$k" "/Library/Extensions/$k"
    chown -R root:wheel "/Library/Extensions/$k"
    chmod -R 755 "/Library/Extensions/$k"
done

echo "=== 2/3 Rebuild AuxiliaryKernelExtensions.kc ==="
kmutil create -n aux --volume-root / --allow-missing-kdk \
  -B /System/Library/KernelCollections/BootKernelExtensions.kc \
  -S /System/Library/KernelCollections/SystemKernelExtensions.kc \
  --repository /Library/Extensions \
  -A /Library/KernelCollections/AuxiliaryKernelExtensions.kc.new -z
kmutil inspect -a x86_64 -A /Library/KernelCollections/AuxiliaryKernelExtensions.kc.new | grep -i nullmoth
mv -f /Library/KernelCollections/AuxiliaryKernelExtensions.kc.new \
      /Library/KernelCollections/AuxiliaryKernelExtensions.kc
ls -lh /Library/KernelCollections/AuxiliaryKernelExtensions.kc

echo "=== 3/3 Sync config.plist (nvfboffline=1 nvflip=1) to EFI ==="
if [ ! -f /Volumes/EFI/EFI/OC/config.plist ]; then
    diskutil mount disk0s1 2>/dev/null || diskutil mount disk0s5 2>/dev/null || true
fi
if [ -f /Volumes/EFI/EFI/OC/config.plist ]; then
    cp -f "$EFI_CFG" /Volumes/EFI/EFI/OC/config.plist
    echo "Synced $EFI_CFG -> /Volumes/EFI/EFI/OC/config.plist"
    grep -o "nvfboffline=[^ <]*\|nvflip=[^ <]*" /Volumes/EFI/EFI/OC/config.plist || true
else
    echo "ERROR: /Volumes/EFI/EFI/OC/config.plist not found! Please mount your EFI partition and copy $EFI_CFG"
    exit 1
fi

echo "=== DONE! Please reboot to activate nvfboffline=1 + nvflip=1 ==="
