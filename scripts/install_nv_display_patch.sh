#!/bin/bash
# Install patched NVRMFB.kext (nvfboffline=1 hot-plug) + NVAccel.kext (nvflip=1 zero-copy flip)
# No background daemon / LaunchDaemon needed, and no private files required!
set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
    echo "Please run with sudo: sudo bash $0 [--kext-dir <dir>] [--skip-efi]"
    exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$SCRIPT_DIR/.." && pwd)"
KEXT_DIR=""
SKIP_EFI=0

while [ $# -gt 0 ]; do
    case "$1" in
        --kext-dir) KEXT_DIR="$2"; shift 2 ;;
        --skip-efi) SKIP_EFI=1; shift ;;
        *) echo "Unknown argument: $1"; exit 1 ;;
    esac
done

if [ -z "$KEXT_DIR" ]; then
    MAJOR="$(sw_vers -productVersion | cut -d. -f1)"
    SUBDIR="macos26"
    [ "$MAJOR" -lt 26 ] && SUBDIR="macos15"
    if [ -d "$SCRIPT_DIR/$SUBDIR/NVRMFB.kext" ]; then
        KEXT_DIR="$SCRIPT_DIR/$SUBDIR"
    elif [ -d "$REPO/build/nvrmfb-offline/NVRMFB.kext" ]; then
        KEXT_DIR="$REPO/build/nvrmfb-offline"
    else
        KEXT_DIR="$SCRIPT_DIR"
    fi
fi

[ -d "$KEXT_DIR/NVRMFB.kext" ] || { echo "Missing $KEXT_DIR/NVRMFB.kext"; exit 1; }
[ -d "$KEXT_DIR/NVAccel.kext" ] || { echo "Missing $KEXT_DIR/NVAccel.kext"; exit 1; }
echo "Using kexts from: $KEXT_DIR"

# Clean up any legacy local.nvflip LaunchDaemon if present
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
    cp -R "$KEXT_DIR/$k" "/Library/Extensions/$k"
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

if [ "$SKIP_EFI" = "0" ]; then
    echo "=== 3/3 Ensure boot-args (nvfbheads=2 nvagdcheads=1 nvfboffline=1 nvflip=1) in EFI config.plist ==="
    if [ ! -f /Volumes/EFI/EFI/OC/config.plist ]; then
        for dev in $(diskutil list | awk '/EFI/ {print $NF}'); do
            diskutil mount "$dev" >/dev/null 2>&1 || true
            [ -f /Volumes/EFI/EFI/OC/config.plist ] && break
        done
    fi
    if [ -f /Volumes/EFI/EFI/OC/config.plist ]; then
        cp -f /Volumes/EFI/EFI/OC/config.plist /Volumes/EFI/EFI/OC/config.plist.bak
        python3 - <<'PY'
import plistlib
p = "/Volumes/EFI/EFI/OC/config.plist"
with open(p, "rb") as f:
    d = plistlib.load(f)
guid = "7C436110-AB2A-4BBB-A880-FE41995C9F82"
args = d["NVRAM"]["Add"][guid].get("boot-args", "").split()
# Remove buggy polling arg if present
args = [a for a in args if not a.startswith("nvfbhotplugpoll=")]
for key, val in (("nvfbheads", "2"), ("nvagdcheads", "1"), ("nvfboffline", "1"), ("nvflip", "1")):
    prefix = key + "="
    if not any(a.startswith(prefix) for a in args):
        args.append(prefix + val)
d["NVRAM"]["Add"][guid]["boot-args"] = " ".join(args)
with open(p, "wb") as f:
    plistlib.dump(d, f, sort_keys=False)
print("Updated /Volumes/EFI/EFI/OC/config.plist boot-args:")
print(" ", d["NVRAM"]["Add"][guid]["boot-args"])
PY
    else
        echo "NOTE: /Volumes/EFI/EFI/OC/config.plist not mounted; add 'nvfbheads=2 nvagdcheads=1 nvfboffline=1 nvflip=1' to your boot-args manually."
    fi
fi

echo "=== DONE! Reboot to activate nvfboffline=1 + nvflip=1 ==="
