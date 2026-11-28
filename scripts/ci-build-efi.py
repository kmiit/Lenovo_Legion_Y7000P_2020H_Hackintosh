#!/usr/bin/env python3
"""Assemble and validate the public GitHub Release EFI with zero private files.

Intended for GitHub Actions (macos-26 runner with acpica, llvm, lld, Xcode) or local execution.
Downloads pinned official OpenCore & upstream kexts, compiles all custom ACPI/UEFI/kext
components from tracked sources & patches, validates with build-efi.py + ocvalidate, and
packages dist/Lenovo_Legion_Y7000P_2020H_EFI.zip and dist/SSDT-dGPU-Off.aml.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# Pinned upstream release versions matching config/config.plist
OPENCORE_TAG = "1.0.8"
UPSTREAM_RELEASES = [
    # (owner/repo, tag_or_None_for_latest, asset_regex, [(src_name_inside_zip, dst_kext_name), ...])
    ("acidanthera/Lilu", "1.7.2", r"Lilu-.*-RELEASE\.zip$", [("Lilu.kext", "Lilu.kext")]),
    (
        "acidanthera/VirtualSMC",
        "1.3.8",
        r"VirtualSMC-.*-RELEASE\.zip$",
        [
            ("VirtualSMC.kext", "VirtualSMC.kext"),
            ("SMCBatteryManager.kext", "SMCBatteryManager.kext"),
            ("SMCProcessor.kext", "SMCProcessor.kext"),
        ],
    ),
    ("acidanthera/WhateverGreen", "1.7.1", r"WhateverGreen-.*-RELEASE\.zip$", [("WhateverGreen.kext", "WhateverGreen.kext")]),
    ("acidanthera/AppleALC", "1.9.8", r"AppleALC-.*-RELEASE\.zip$", [("AppleALC.kext", "AppleALC.kext")]),
    ("acidanthera/BrightnessKeys", "1.0.3", r"BrightnessKeys-.*-RELEASE\.zip$", [("BrightnessKeys.kext", "BrightnessKeys.kext")]),
    ("acidanthera/BrcmPatchRAM", "2.7.2", r"BrcmPatchRAM-.*-RELEASE\.zip$", [("BlueToolFixup.kext", "BlueToolFixup.kext")]),
    ("acidanthera/CpuTscSync", "1.1.2", r"CpuTscSync-.*-RELEASE\.zip$", [("CpuTscSync.kext", "CpuTscSync.kext")]),
    ("1Revenger1/ECEnabler", "1.0.6", r"ECEnabler-.*-RELEASE\.zip$", [("ECEnabler.kext", "ECEnabler.kext")]),
    (
        "OpenIntelWireless/IntelBluetoothFirmware",
        "v2.4.0",
        r"IntelBluetooth.*\.zip$",
        [
            ("IntelBluetoothFirmware.kext", "IntelBluetoothFirmware.kext"),
            ("IntelBTPatcher.kext", "IntelBTPatcher.kext"),
        ],
    ),
    ("Mieze/RTL8111_driver_for_OS_X", "v3.0.0", r"RealtekRTL8111-.*\.zip$", [("RealtekRTL8111.kext", "RealtekRTL8111.kext")]),
    (
        "VoodooI2C/VoodooI2C",
        "v2.9.1",
        r"VoodooI2C-.*-RELEASE\.zip$",
        [("VoodooI2C.kext", "VoodooI2C.kext"), ("VoodooI2CHID.kext", "VoodooI2CHID.kext")],
    ),
    ("laobamac/SimpleHDA", "v1.0.3-alpha", r"SimpleHDA.*RELEASE.*\.zip$", [("SimpleHDA.kext", "SimpleHDA.kext")]),
]


def run(cmd, cwd=None, env=None):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, check=True)


def github_headers():
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "y7000p-ci"}
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def fetch_json(url):
    req = urllib.request.Request(url, headers=github_headers())
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download(url, dest: Path):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        return dest
    print(f"Downloading {url} -> {dest.name}", flush=True)
    req = urllib.request.Request(url, headers=github_headers())
    with urllib.request.urlopen(req, timeout=180) as resp, dest.open("wb") as out:
        shutil.copyfileobj(resp, out)
    return dest


def resolve_release_asset(repo: str, tag: str | None, pattern: str):
    candidates = []
    if tag:
        candidates.append(f"https://api.github.com/repos/{repo}/releases/tags/{tag}")
        if not tag.startswith("v"):
            candidates.append(f"https://api.github.com/repos/{repo}/releases/tags/v{tag}")
    candidates.append(f"https://api.github.com/repos/{repo}/releases/latest")
    candidates.append(f"https://api.github.com/repos/{repo}/releases?per_page=10")

    rx = re.compile(pattern, re.IGNORECASE)
    last_err = None
    for url in candidates:
        try:
            data = fetch_json(url)
        except Exception as err:
            last_err = err
            continue
        releases = data if isinstance(data, list) else [data]
        for rel in releases:
            for asset in rel.get("assets", []):
                if rx.search(asset["name"]):
                    return asset["name"], asset["browser_download_url"]
    raise RuntimeError(f"Could not find asset matching {pattern!r} in {repo} (tag={tag}): {last_err}")


def extract_zip(archive: Path, target: Path):
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(target)
    return target


def find_bundle(root: Path, bundle_name: str) -> Path:
    matches = [p for p in root.rglob(bundle_name) if p.is_dir() and "__MACOSX" not in p.parts]
    if not matches:
        raise FileNotFoundError(f"{bundle_name} not found inside {root}")
    # Prefer Release over Debug when both exist in an archive
    matches.sort(key=lambda p: ("debug" in str(p).lower(), len(p.parts)))
    return matches[0]


def copy_bundle(src: Path, dst: Path):
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, symlinks=True, ignore=shutil.ignore_patterns("._*", ".DS_Store"))


def compile_acpi(out_acpi: Path, extras_dir: Path):
    out_acpi.mkdir(parents=True, exist_ok=True)
    extras_dir.mkdir(parents=True, exist_ok=True)
    for dsl in sorted((REPO / "ACPI").glob("SSDT-*.dsl")):
        target_dir = extras_dir if dsl.name == "SSDT-dGPU-Off.dsl" else out_acpi
        prefix = target_dir / dsl.stem
        run(["iasl", "-ve", "-p", str(prefix), str(dsl)])


def compile_bdprochot(out_efi: Path, work: Path):
    llvm_prefix = Path(os.environ.get("LLVM_PREFIX", "/opt/homebrew/opt/llvm"))
    clang = llvm_prefix / "bin/clang"
    if not clang.exists():
        clang = Path("/usr/local/opt/llvm/bin/clang")
    if not clang.exists():
        raise FileNotFoundError("LLVM clang with lld not found; install via `brew install llvm`")
    obj = work / "bdprochot.obj"
    run([
        clang,
        "-target", "x86_64-unknown-windows",
        "-ffreestanding",
        "-fno-stack-protector",
        "-mno-red-zone",
        "-fshort-wchar",
        "-O2",
        "-c", str(REPO / "drivers/bdprochot.c"),
        "-o", str(obj),
    ])
    lld_candidates = [
        Path(shutil.which("lld-link")) if shutil.which("lld-link") else None,
        Path("/opt/homebrew/opt/lld/bin/lld-link"),
        Path("/usr/local/opt/lld/bin/lld-link"),
        clang.parent / "lld-link",
    ]
    lld_link = next((p for p in lld_candidates if p and p.exists()), None)
    if not lld_link:
        raise FileNotFoundError("lld-link not found; install via `brew install lld`")
    tmp_efi = work / out_efi.name
    run([
        lld_link,
        "/subsystem:efi_boot_service_driver",
        "/entry:efi_main",
        "/dll",
        f"/out:{tmp_efi}",
        str(obj),
    ])
    out_efi.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(tmp_efi, out_efi)


def ensure_mackernelsdk(work: Path) -> Path:
    sdk = work / "MacKernelSDK"
    if not sdk.exists():
        run(["git", "clone", "--depth", "1", "https://github.com/acidanthera/MacKernelSDK.git", str(sdk)])
    return sdk


def compile_btvscfix(lilu_debug_kext: Path, mackernelsdk: Path, out_kext: Path, work: Path):
    khdr = mackernelsdk / "Headers"
    lilu_res = lilu_debug_kext / "Contents/Resources"
    plugin_start = lilu_res / "Library/plugin_start.cpp"
    if not plugin_start.exists():
        lilu_src = work / "Lilu-src"
        if not lilu_src.exists():
            run(["git", "clone", "--depth", "1", "--branch", "1.7.2", "https://github.com/acidanthera/Lilu.git", str(lilu_src)])
        lilu_res = lilu_src / "Lilu"
        plugin_start = lilu_src / "Lilu/Library/plugin_start.cpp"

    common = [
        "-arch", "x86_64",
        "-mmacosx-version-min=12.0",
        "-fapple-kext",
        "-mkernel",
        "-nostdinc",
        f"-I{khdr}",
        f"-I{lilu_res}",
        "-DKERNEL", "-DKERNEL_PRIVATE", "-DDRIVER_PRIVATE", "-DAPPLE", "-DNeXT",
        "-DPRODUCT_NAME=BTVSCFix",
        "-DMODULE_VERSION=1.0.0",
        "-DLILU_CUSTOM_KMOD_INIT=1",
        "-O2",
    ]
    cpp_flags = common + ["-std=c++17", "-fno-rtti", "-fno-exceptions", "-fno-builtin", "-fno-common"]
    bdir = work / "btvscfix"
    bdir.mkdir(parents=True, exist_ok=True)
    run(["xcrun", "clang++", *cpp_flags, "-c", str(REPO / "kext/BTVSCFix/BTVSCFix.cpp"), "-o", str(bdir / "BTVSCFix.o")])
    run(["xcrun", "clang++", *cpp_flags, "-c", str(plugin_start), "-o", str(bdir / "plugin_start.o")])
    run(["xcrun", "clang", *common, "-c", str(REPO / "kext/BTVSCFix/kmod.c"), "-o", str(bdir / "kmod.o")])

    macos_dir = out_kext / "Contents/MacOS"
    macos_dir.mkdir(parents=True, exist_ok=True)
    link_cmd = [
        "xcrun", "clang++", "-arch", "x86_64", "-mmacosx-version-min=12.0",
        "-fapple-kext", "-nostdlib", "-Xlinker", "-kext",
        "-Wl,-undefined,dynamic_lookup",
        "-lkmodc++", "-lkmod", "-lcc_kext",
        str(bdir / "BTVSCFix.o"), str(bdir / "plugin_start.o"), str(bdir / "kmod.o"),
        "-o", str(macos_dir / "BTVSCFix"),
    ]
    run(link_cmd)
    shutil.copy2(REPO / "kext/BTVSCFix/Info.plist", out_kext / "Contents/Info.plist")


def build_patched_nvmefix(lilu_debug_kext: Path, mackernelsdk: Path, out_kext: Path, work: Path):
    src = work / "NVMeFix-src"
    if src.exists():
        shutil.rmtree(src)
    run(["git", "clone", "--depth", "1", "--branch", "master", "https://github.com/acidanthera/NVMeFix.git", str(src)])
    run(["git", "-C", str(src), "apply", str(REPO / "kext/NVMeFix/nvmefix-apst-uaf.patch")])
    (src / "MacKernelSDK").symlink_to(mackernelsdk)
    copy_bundle(lilu_debug_kext, src / "Lilu.kext")
    dd = work / "dd-nvmefix"
    run([
        "xcodebuild",
        "-project", str(src / "NVMeFix.xcodeproj"),
        "-scheme", "NVMeFix",
        "-configuration", "Release",
        "ARCHS=x86_64",
        "ONLY_ACTIVE_ARCH=NO",
        "CODE_SIGN_IDENTITY=",
        "CODE_SIGNING_REQUIRED=NO",
        f"SYMROOT={dd}",
        "build",
    ])
    copy_bundle(dd / "Release/NVMeFix.kext", out_kext)


def build_patched_voodoops2(mackernelsdk: Path, out_kext: Path, work: Path):
    src = work / "VoodooPS2-src"
    if src.exists():
        shutil.rmtree(src)
    run(["git", "clone", "--depth", "1", "--branch", "2.3.7", "--recurse-submodules", "https://github.com/acidanthera/VoodooPS2.git", str(src)])
    run(["git", "-C", str(src), "apply", str(REPO / "kext/VoodooPS2Keyboard/y7000p-numlock-ite8910.patch")])
    (src / "MacKernelSDK").symlink_to(mackernelsdk)
    dd = work / "dd-voodoops2"
    run([
        "xcodebuild",
        "-project", str(src / "VoodooPS2Controller.xcodeproj"),
        "-configuration", "Release",
        "ARCHS=x86_64",
        "ONLY_ACTIVE_ARCH=NO",
        "CODE_SIGN_IDENTITY=",
        "CODE_SIGNING_REQUIRED=NO",
        f"SYMROOT={dd}",
        "build",
    ])
    copy_bundle(dd / "Release/VoodooPS2Controller.kext", out_kext)


def download_airportitlwm(dl_dir: Path, extract_root: Path, out_kext: Path):
    # laobamac/itlwm publishes macOS 26 (Tahoe) / 15 AirportItlwm 2.4.0 builds
    for pattern in (r"AirportItlwm-Tahoe-.*RELEASE.*\.zip$", r"AirportItlwm.*Tahoe.*\.zip$", r"AirportItlwm.*RELEASE.*\.zip$"):
        try:
            name, url = resolve_release_asset("laobamac/itlwm", None, pattern)
            arc = download(url, dl_dir / f"itlwm-{name}")
            ex = extract_zip(arc, extract_root / "itlwm")
            copy_bundle(find_bundle(ex, "AirportItlwm.kext"), out_kext)
            return
        except Exception as err:
            print(f"note: laobamac/itlwm pattern {pattern} skipped: {err}", flush=True)
    raise RuntimeError("Failed to download AirportItlwm.kext from laobamac/itlwm")


def download_amfipass(dl_dir: Path, extract_root: Path, out_kext: Path):
    urls = [
        "https://raw.githubusercontent.com/dortania/OpenCore-Legacy-Patcher/main/payloads/Kexts/Acidanthera/AMFIPass-v1.4.1-RELEASE.zip",
    ]
    for repo in ("kaoskinkae/AMFIPass",):
        try:
            _, u = resolve_release_asset(repo, "v1.4.1", r"AMFIPass.*\.zip$")
            urls.insert(0, u)
            break
        except Exception:
            pass
    for idx, url in enumerate(urls):
        try:
            arc = download(url, dl_dir / f"AMFIPass-{idx}.zip")
            ex = extract_zip(arc, extract_root / f"amfipass-{idx}")
            copy_bundle(find_bundle(ex, "AMFIPass.kext"), out_kext)
            return
        except Exception as err:
            print(f"note: AMFIPass source {url} failed: {err}", flush=True)
    raise RuntimeError("Failed to download AMFIPass.kext 1.4.1")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=REPO / "dist")
    parser.add_argument("--work", type=Path, default=REPO / "build/ci-efi-work")
    args = parser.parse_args()

    out_dir = args.out.resolve()
    work = args.work.resolve()
    dl_dir = work / "downloads"
    ex_dir = work / "extracted"
    stage_efi = work / "stage-EFI"
    extras_dir = work / "extras"

    out_dir.mkdir(parents=True, exist_ok=True)
    dl_dir.mkdir(parents=True, exist_ok=True)
    if stage_efi.exists():
        shutil.rmtree(stage_efi)
    if extras_dir.exists():
        shutil.rmtree(extras_dir)

    for sub in ("BOOT", "OC/ACPI", "OC/Drivers", "OC/Kexts", "OC/Resources", "OC/Tools"):
        (stage_efi / sub).mkdir(parents=True, exist_ok=True)

    # 1. OpenCorePkg (includes OpenHfsPlus.efi, OpenRuntime.efi, ResetNvramEntry.efi, tools & ocvalidate)
    oc_name, oc_url = resolve_release_asset("acidanthera/OpenCorePkg", OPENCORE_TAG, r"OpenCore-.*-RELEASE\.zip$")
    oc_ex = extract_zip(download(oc_url, dl_dir / oc_name), ex_dir / "OpenCore")
    x64_efi = oc_ex / "X64/EFI"
    shutil.copy2(x64_efi / "BOOT/BOOTx64.efi", stage_efi / "BOOT/BOOTx64.efi")
    shutil.copy2(x64_efi / "OC/OpenCore.efi", stage_efi / "OC/OpenCore.efi")
    for drv in ("OpenHfsPlus.efi", "OpenRuntime.efi", "ResetNvramEntry.efi"):
        shutil.copy2(x64_efi / "OC/Drivers" / drv, stage_efi / "OC/Drivers" / drv)
    for tool in ("ControlMsrE2.efi", "OpenShell.efi"):
        shutil.copy2(x64_efi / "OC/Tools" / tool, stage_efi / "OC/Tools" / tool)
    ocvalidate = oc_ex / "Utilities/ocvalidate/ocvalidate"
    ocvalidate.chmod(0o755)

    # 2. Compile ACPI SSDTs + BdProchot.efi
    compile_acpi(stage_efi / "OC/ACPI", extras_dir)
    compile_bdprochot(stage_efi / "OC/Drivers/BdProchot.efi", work)

    # 4. Download Lilu DEBUG SDK for building Lilu plugins (BTVSCFix + NVMeFix)
    lilu_dbg_name, lilu_dbg_url = resolve_release_asset("acidanthera/Lilu", "1.7.2", r"Lilu-.*-DEBUG\.zip$")
    lilu_dbg_ex = extract_zip(download(lilu_dbg_url, dl_dir / lilu_dbg_name), ex_dir / "Lilu-DEBUG")
    lilu_debug_kext = find_bundle(lilu_dbg_ex, "Lilu.kext")

    # 5. Download pinned upstream kexts
    for repo, tag, pattern, bundles in UPSTREAM_RELEASES:
        name, url = resolve_release_asset(repo, tag, pattern)
        arc = download(url, dl_dir / f"{repo.replace('/', '_')}-{name}")
        ex = extract_zip(arc, ex_dir / repo.replace("/", "_"))
        for src_name, dst_name in bundles:
            copy_bundle(find_bundle(ex, src_name), stage_efi / "OC/Kexts" / dst_name)

    download_airportitlwm(dl_dir, ex_dir, stage_efi / "OC/Kexts/AirportItlwm.kext")
    download_amfipass(dl_dir, ex_dir, stage_efi / "OC/Kexts/AMFIPass.kext")

    # 6. Build custom & patched kexts from tracked sources/patches
    intel_bt_plist = stage_efi / "OC/Kexts/IntelBTUSBName.kext/Contents/Info.plist"
    intel_bt_plist.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO / "kext/IntelBTUSBName/Info.plist", intel_bt_plist)

    mackernelsdk = ensure_mackernelsdk(work)
    compile_btvscfix(lilu_debug_kext, mackernelsdk, stage_efi / "OC/Kexts/BTVSCFix.kext", work)
    build_patched_nvmefix(lilu_debug_kext, mackernelsdk, stage_efi / "OC/Kexts/NVMeFix.kext", work)
    build_patched_voodoops2(mackernelsdk, stage_efi / "OC/Kexts/VoodooPS2Controller.kext", work)

    # 7. Public config.plist + full validation (build-efi.py --public + ocvalidate)
    shutil.copy2(REPO / "config/config.plist", stage_efi / "OC/config.plist")
    public_efi = work / "public/EFI"
    run([
        sys.executable,
        str(REPO / "scripts/build-efi.py"),
        "--public",
        "--efi", str(stage_efi),
        "--output", str(public_efi),
        "--ocvalidate", str(ocvalidate),
    ])

    # 8. Package Release zip + optional SSDT-dGPU-Off.aml
    efi_zip = out_dir / "Lenovo_Legion_Y7000P_2020H_EFI.zip"
    if efi_zip.exists():
        efi_zip.unlink()
    run(["zip", "-rq", str(efi_zip), "EFI"], cwd=public_efi.parent)

    dgpu_off = extras_dir / "SSDT-dGPU-Off.aml"
    if dgpu_off.exists():
        shutil.copy2(dgpu_off, out_dir / "SSDT-dGPU-Off.aml")

    print(f"Built {efi_zip} ({efi_zip.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
