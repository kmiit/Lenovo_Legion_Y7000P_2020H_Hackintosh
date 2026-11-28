#!/usr/bin/env python3
"""Validate an EFI template and build a separate copy with private SMBIOS values."""
import argparse
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parent.parent
KEYS = ("SystemProductName", "SystemSerialNumber", "MLB", "SystemUUID", "ROM")
STRING_KEYS = KEYS[:-1]
IGNORED_NAMES = {".DS_Store"}


def is_ignored_name(name):
    return name in IGNORED_NAMES or name.startswith("._")


def read_plist(path):
    with path.open("rb") as stream:
        value = plistlib.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"{path}: expected a plist dictionary")
    return value


def write_plist(path, value):
    with path.open("wb") as stream:
        plistlib.dump(value, stream, sort_keys=False)


def detect_local_rom(interfaces=("en0", "en1")):
    """Read a 6-byte NIC MAC address dynamically from the host, or fall back to a random unicast MAC."""
    mac_re = re.compile(r"\bether\s+([0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5})\b")
    for iface in interfaces:
        try:
            proc = subprocess.run(
                ["ifconfig", iface], capture_output=True, text=True, check=False
            )
        except OSError:
            break
        match = mac_re.search(proc.stdout)
        if match:
            raw = bytes(int(part, 16) for part in match.group(1).split(":"))
            if raw != bytes(6):
                return raw
    raw = bytearray(os.urandom(6))
    raw[0] = (raw[0] | 0x02) & 0xFE  # locally administered unicast MAC
    return bytes(raw)


def public_smbios(product="MacBookPro16,1"):
    """Blank SMBIOS identity suitable for public GitHub Release EFI packages."""
    return {
        "SystemProductName": product,
        "SystemSerialNumber": "",
        "MLB": "",
        "SystemUUID": "",
        "ROM": b"",
    }


def load_smbios(path, auto_rom=False):
    smbios = read_plist(path)
    required = STRING_KEYS if auto_rom else KEYS
    missing = [key for key in required if not smbios.get(key)]
    if missing:
        raise ValueError(f"{path}: missing {', '.join(missing)}")
    if any(not isinstance(smbios[key], str) or not smbios[key].strip() for key in STRING_KEYS):
        raise ValueError(f"{path}: SMBIOS identity fields must be nonempty strings")
    rom = smbios.get("ROM")
    if auto_rom and (rom is None or rom == b""):
        rom = detect_local_rom()
        print(f"info: ROM auto-detected dynamically as {rom.hex(':')}", file=sys.stderr)
    if not isinstance(rom, bytes) or len(rom) != 6:
        raise ValueError(f"{path}: ROM must be six bytes of plist data")
    try:
        uuid.UUID(smbios["SystemUUID"])
    except ValueError as error:
        raise ValueError(f"{path}: invalid SystemUUID") from error
    if rom == bytes(6):
        print("warning: ROM is all zeros, set it to the Ethernet MAC address", file=sys.stderr)
    result = {key: smbios[key] for key in STRING_KEYS}
    result["ROM"] = rom
    return result


def normalized_relpath(name):
    # OpenCore accepts backslashes; reject empty, absolute, or parent-traversing paths.
    path = PurePosixPath(name.replace("\\", "/"))
    if not name or path.is_absolute() or ".." in path.parts:
        raise ValueError(f"Invalid EFI path: {name!r}")
    return path


def required_path(root, name, directory=False):
    path = normalized_relpath(name)
    target = root.joinpath(*path.parts)
    if root.resolve() not in target.resolve().parents:
        raise ValueError(f"EFI path escapes its directory: {name!r}")
    if not (target.is_dir() if directory else target.is_file()):
        raise ValueError(f"Missing EFI {'directory' if directory else 'file'}: {target}")
    return target


def ensure_no_unused_entries(directory, used_names):
    if not directory.is_dir():
        return
    extras = sorted(
        item.name for item in directory.iterdir()
        if not is_ignored_name(item.name) and item.name not in used_names
    )
    if extras:
        raise ValueError(f"Unreferenced EFI entries in {directory}: {', '.join(extras)}")


def validate_efi(efi):
    required_path(efi, "BOOT/BOOTx64.efi")
    required_path(efi, "OC/OpenCore.efi")
    config = read_plist(required_path(efi, "OC/config.plist"))
    oc = efi / "OC"

    for section, key, folder in (("ACPI", "Add", "ACPI"),
                                 ("UEFI", "Drivers", "Drivers"),
                                 ("Misc", "Tools", "Tools")):
        used = set()
        for entry in config[section][key]:
            if entry.get("Enabled"):
                required_path(oc / folder, entry["Path"])
                used.add(normalized_relpath(entry["Path"]).parts[0])
        ensure_no_unused_entries(oc / folder, used)

    used_kexts = set()
    for entry in config["Kernel"]["Add"]:
        if not entry.get("Enabled"):
            continue
        bundle = required_path(oc / "Kexts", entry["BundlePath"], directory=True)
        read_plist(required_path(bundle, entry["PlistPath"]))
        if entry["ExecutablePath"]:
            required_path(bundle, entry["ExecutablePath"])
        used_kexts.add(normalized_relpath(entry["BundlePath"]).parts[0])
    ensure_no_unused_entries(oc / "Kexts", used_kexts)

    return config


def run_validator(validator, config_path):
    if validator:
        subprocess.run([str(validator.resolve()), str(config_path)], check=True)


def replace_directory(stage, output, backup):
    if output.exists():
        output.rename(backup)
    try:
        stage.rename(output)
    except OSError:
        if backup.exists():
            backup.rename(output)
        raise


def build_efi(source, output, smbios, validator=None):
    validate_efi(source)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.is_symlink() or (output.exists() and not output.is_dir()):
        raise ValueError(f"Refusing to replace a non-directory or symlink: {output}")
    with tempfile.TemporaryDirectory(prefix=".efi-build-", dir=output.parent) as temporary:
        stage = Path(temporary) / "EFI"
        shutil.copytree(source, stage, ignore=shutil.ignore_patterns("._*", ".DS_Store"))
        config_path = stage / "OC/config.plist"
        config = read_plist(config_path)
        config["PlatformInfo"]["Generic"].update({key: smbios[key] for key in KEYS})
        write_plist(config_path, config)
        validate_efi(stage)
        run_validator(validator, config_path)
        replace_directory(stage, output, Path(temporary) / "previous-EFI")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--efi", type=Path, default=REPO / "EFI", help="path to the EFI template directory")
    parser.add_argument("--output", type=Path, help="output EFI directory (default: build/EFI, or build/release/EFI with --public)")
    parser.add_argument("--smbios", type=Path, default=REPO.parent / "private/smbios.plist")
    parser.add_argument("--auto-rom", action="store_true", help="auto-detect local NIC MAC for ROM when omitted in smbios.plist")
    parser.add_argument("--public", action="store_true", help="build a clean GitHub-shareable Release EFI with blank SMBIOS (no private file needed)")
    parser.add_argument("--ocvalidate", type=Path, help="ocvalidate matching the OpenCore version")
    parser.add_argument("--check", action="store_true", help="check the EFI template without reading private SMBIOS or building")
    args = parser.parse_args()

    try:
        if args.check:
            validate_efi(args.efi)
            run_validator(args.ocvalidate, args.efi / "OC/config.plist")
            print("EFI template paths and plist files verified")
        elif args.public:
            output = args.output or (REPO / "build/release/EFI")
            build_efi(args.efi, output, public_smbios(), args.ocvalidate)
            print(f"built public release {output}")
        else:
            output = args.output or (REPO / "build/EFI")
            build_efi(args.efi, output, load_smbios(args.smbios, auto_rom=args.auto_rom), args.ocvalidate)
            print(f"built {output}")
    except (OSError, ValueError, KeyError, plistlib.InvalidFileException, subprocess.CalledProcessError) as error:
        print(f"build-efi: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
