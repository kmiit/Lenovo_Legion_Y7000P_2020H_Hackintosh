#!/bin/bash
# Build patched NVRMFB.kext (nvfboffline=1) + NVAccel.kext (nvflip=1) for macOS 26 & 15
# from public upstream sources (zero private files).
# Usage: bash scripts/ci-build-nv-kexts.sh [out_dir] [work_dir]
set -euo pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$REPO/dist}"
WORK="${2:-$REPO/build/ci-nv-work}"
PATCH="$REPO/kext/NVRMFB/nvrmfb-offline-hotplug.patch"

NV_DRIVER_REPO="${NV_DRIVER_REPO:-https://github.com/nullmoth/nvidia-macos-driver.git}"
NV_DRIVER_TAG="${NV_DRIVER_TAG:-v3.1}"
OGKM_REPO="${OGKM_REPO:-https://github.com/NVIDIA/open-gpu-kernel-modules.git}"
OGKM_TAG="${OGKM_TAG:-620.70.06}"

[ -f "$PATCH" ] || { echo "Missing patch: $PATCH"; exit 1; }
mkdir -p "$OUT" "$WORK"
OUT="$(cd "$OUT" && pwd)"
WORK="$(cd "$WORK" && pwd)"

DRIVER_DIR="$WORK/nvidia-macos-driver"
OGKM_DIR="$WORK/ogkm-$OGKM_TAG"

if [ ! -d "$DRIVER_DIR/.git" ]; then
    echo "=== Cloning nvidia-macos-driver ($NV_DRIVER_TAG) ==="
    git clone --depth 1 --branch "$NV_DRIVER_TAG" "$NV_DRIVER_REPO" "$DRIVER_DIR"
else
    git -C "$DRIVER_DIR" checkout -- .
fi

echo "=== Applying nvrmfb-offline-hotplug.patch ==="
git -C "$DRIVER_DIR" apply --check "$PATCH"
git -C "$DRIVER_DIR" apply "$PATCH"

if [ ! -d "$OGKM_DIR/.git" ]; then
    echo "=== Sparse-cloning open-gpu-kernel-modules ($OGKM_TAG headers) ==="
    git clone --depth 1 --branch "$OGKM_TAG" --filter=blob:none --sparse "$OGKM_REPO" "$OGKM_DIR"
    git -C "$OGKM_DIR" sparse-checkout set \
        src/common/sdk/nvidia/inc \
        src/common/inc \
        src/common/shared/inc \
        src/common/unix/common/inc \
        src/common/unix/common/utils/interface \
        src/common/unix/nvidia-push/interface \
        src/common/modeset \
        src/common/nvlink/interface \
        src/common/nvlink/inband/interface \
        src/common/uproc/os/libos-v2.0.0/include \
        src/common/uproc/os/common/include \
        src/nvidia/inc \
        src/nvidia/interface \
        src/nvidia/kernel/inc \
        src/nvidia/generated \
        src/nvidia/src/libraries \
        src/nvidia/src/mm/uvm/interface \
        src/nvidia/arch/nvalloc/unix/include \
        src/nvidia/arch/nvalloc/common/inc \
        src/nvidia-modeset/interface \
        src/nvidia-modeset/include \
        src/nvidia-modeset/kapi/interface \
        src/nvidia-modeset/kapi/include \
        src/nvidia-modeset/os-interface/include
fi

echo "=== Patching OGKM nvkms-kapi.h (620-color-range ABI) ==="
python3 - "$OGKM_DIR/src/nvidia-modeset/kapi/interface/nvkms-kapi.h" <<'PY'
import sys
p = sys.argv[1]
s = open(p).read()
if "NvU32 colorRange;" not in s:
    a1 = "    NvU32 colorBpc;\n};"
    r1 = """    NvU32 colorBpc;

    /*!
     * Output color range: 0 = no preference (NVKMS chooses), 1 = full, 2 = limited (16-235).
     */
    NvU32 colorRange;
};"""
    assert s.count(a1) == 1, f"a1 count {s.count(a1)}"
    s = s.replace(a1, r1, 1)
    a2 = "        NvBool vrrEnabledChanged               : 1;\n    } flags;"
    r2 = "        NvBool vrrEnabledChanged               : 1;\n        NvBool colorRangeChanged               : 1;\n    } flags;"
    assert s.count(a2) == 1, f"a2 count {s.count(a2)}"
    s = s.replace(a2, r2, 1)
    open(p, "w").write(s)
    print("Patched nvkms-kapi.h")
else:
    print("nvkms-kapi.h already patched")
PY

mkdir -p "$OGKM_DIR/src/nvidia/_out/Darwin_x86_64"
echo "clang -DNV_DARWIN" > "$OGKM_DIR/src/nvidia/_out/Darwin_x86_64/compile_cmds.sh"

STAGE="$WORK/pkg"
rm -rf "$STAGE"
mkdir -p "$STAGE/macos26" "$STAGE/macos15"

SDK_VER="$(xcrun --show-sdk-version)"
export MACOSX_DEPLOYMENT_TARGET="$SDK_VER"
echo "=== Building NVRMFB.kext (MINVER=$SDK_VER) ==="
MINVER="$SDK_VER" OGKM="$OGKM_DIR" bash "$DRIVER_DIR/build/fb_build.sh" "$DRIVER_DIR/kexts" "$STAGE/macos26"
cp -R "$STAGE/macos26/NVRMFB.kext" "$STAGE/macos15/NVRMFB.kext"

echo "=== Building NVAccel.kext (macOS 26 Tahoe) ==="
NM_TAHOE=1 OGKM="$OGKM_DIR" bash "$DRIVER_DIR/build/accel_build.sh" "$DRIVER_DIR/kexts/NVRM" "$STAGE/macos26"

echo "=== Building NVAccel.kext (macOS 15 Sequoia) ==="
/usr/bin/env -u NM_TAHOE OGKM="$OGKM_DIR" bash "$DRIVER_DIR/build/accel_build.sh" "$DRIVER_DIR/kexts/NVRM" "$STAGE/macos15"

echo "=== Running NVRMFB host unit tests ==="
for t in \
    test_nvrmfb_hotplug_lifecycle.py \
    test_scanout_reserve.py \
    test_scanout_caps.py \
    test_display_power_retry.py \
    test_fb_boot_retry.py \
    test_fb_hotplug_nub_parent.py \
    test_fb_hotplug_poll.py \
    test_nvrmfb_open_survives_failed_modeset.py \
    test_fb_surround_wiring.py \
    test_fb_color.py \
    test_vram_display_budget.py \
    test_nvrmfb_log_volume.py \
    test_flip_asleep.py \
    test_flip_cache_epoch.py \
    test_fb_bounded_gate.py; do
    echo "  -> $t"
    python3 "$DRIVER_DIR/tools/$t" "$DRIVER_DIR"
done

cp "$REPO/scripts/install_nv_display_patch.sh" "$STAGE/install_nv_display_patch.sh"
chmod +x "$STAGE/install_nv_display_patch.sh"
cp "$REPO/docs/nvidia-usbc-hotplug.md" "$STAGE/README.md"

# Remove intermediate build logs/objects from stage
rm -f "$STAGE"/macos*/*.o "$STAGE"/macos*/*.err

ZIP="$OUT/NVRMFB-NVAccel-v3.1-offline-flip.zip"
rm -f "$ZIP"
(cd "$STAGE" && zip -rq "$ZIP" macos26 macos15 install_nv_display_patch.sh README.md)
ls -lh "$ZIP"
echo "=== Built $ZIP successfully ==="
