"""Build failures must preserve the previous EFI and private identities."""
import importlib.util
import plistlib
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    "build_efi", Path(__file__).resolve().parents[1] / "scripts/build-efi.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class BuildEfiTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.source = root / "source"
        self.output = root / "build/EFI"
        self.config = {
            "ACPI": {"Add": [{"Enabled": True, "Path": "panel.aml"}]},
            "UEFI": {"Drivers": [{"Enabled": True, "Path": "runtime.efi"}]},
            "Misc": {"Tools": [{"Enabled": False, "Path": "unused.efi"}]},
            "Kernel": {"Add": [{"Enabled": True, "BundlePath": "Driver.kext",
                                "PlistPath": "Contents/Info.plist",
                                "ExecutablePath": "Contents/MacOS/Driver"}]},
            "PlatformInfo": {"Generic": {"SystemProductName": "template",
                                         "SpoofVendor": True}},
        }
        for name in ("BOOT/BOOTx64.efi", "OC/OpenCore.efi", "OC/ACPI/panel.aml",
                     "OC/Drivers/runtime.efi", "OC/Kexts/Driver.kext/Contents/MacOS/Driver"):
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture")
        self.write_plist(self.source / "OC/Kexts/Driver.kext/Contents/Info.plist", {})
        self.write_plist(self.source / "OC/config.plist", self.config)
        self.smbios = dict(zip(builder.KEYS, (
            "MacBookPro16,1", "TEST_SERIAL", "TEST_MLB",
            "12345678-1234-1234-1234-123456789ABC", bytes.fromhex("010203040506"))))
        self.output.mkdir(parents=True)
        (self.output / "previous").write_bytes(b"keep")

    @staticmethod
    def write_plist(path, value):
        with path.open("wb") as stream:
            plistlib.dump(value, stream)

    def test_build_merges_only_identity_and_preserves_template(self):
        template = (self.source / "OC/config.plist").read_bytes()
        builder.build_efi(self.source, self.output, self.smbios)
        actual = builder.read_plist(self.output / "OC/config.plist")
        expected = builder.read_plist(self.source / "OC/config.plist")
        expected["PlatformInfo"]["Generic"].update(self.smbios)
        self.assertEqual(actual, expected)
        self.assertEqual((self.source / "OC/config.plist").read_bytes(), template)
        self.assertFalse((self.output / "previous").exists())

    def test_missing_kext_executable_keeps_previous_build(self):
        (self.source / "OC/Kexts/Driver.kext/Contents/MacOS/Driver").unlink()
        with self.assertRaisesRegex(ValueError, "Missing EFI file"):
            builder.build_efi(self.source, self.output, self.smbios)
        self.assertEqual((self.output / "previous").read_bytes(), b"keep")

    def test_validator_failure_keeps_previous_build(self):
        validator = self.source.parent / "reject-validator"
        validator.write_text("#!/bin/sh\nexit 7\n")
        validator.chmod(0o700)
        with self.assertRaises(subprocess.CalledProcessError):
            builder.build_efi(self.source, self.output, self.smbios, validator)
        self.assertEqual((self.output / "previous").read_bytes(), b"keep")
        self.assertEqual(list(self.output.parent.iterdir()), [self.output])

    def test_replacement_failure_restores_previous_build(self):
        rename = Path.rename

        def fail_stage(path, target):
            if path.name == "EFI" and path.parent.name.startswith(".efi-build-"):
                raise OSError("replacement failed")
            return rename(path, target)

        with patch.object(Path, "rename", fail_stage):
            with self.assertRaisesRegex(OSError, "replacement failed"):
                builder.build_efi(self.source, self.output, self.smbios)
        self.assertEqual((self.output / "previous").read_bytes(), b"keep")
        self.assertEqual(list(self.output.parent.iterdir()), [self.output])

    def test_traversal_and_symlink_escape_are_rejected(self):
        for name in ("../source/OC/OpenCore.efi", "/tmp/outside"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                builder.required_path(self.source, name)
        (self.source / "escape").symlink_to(self.output / "previous")
        with self.assertRaisesRegex(ValueError, "escapes"):
            builder.required_path(self.source, "escape")

    def test_invalid_private_identity_is_rejected(self):
        path = self.source.parent / "private.plist"
        for key, value in (("ROM", "010203040506"), ("SystemUUID", "invalid")):
            with self.subTest(key=key):
                invalid = dict(self.smbios)
                invalid[key] = value
                self.write_plist(path, invalid)
                with self.assertRaises(ValueError):
                    builder.load_smbios(path)
        self.write_plist(path, self.smbios)
        self.assertEqual(builder.load_smbios(path), self.smbios)

    def test_unreferenced_efi_files_are_rejected(self):
        stray_dsl = self.source / "OC/ACPI/stray.dsl"
        stray_dsl.write_text("DefinitionBlock (\"\", \"SSDT\", 2, \"T\", \"T\", 0) {}")
        with self.assertRaisesRegex(ValueError, "Unreferenced EFI entries"):
            builder.validate_efi(self.source)
        stray_dsl.unlink()

        orphan_kext = self.source / "OC/Kexts/Orphan.kext"
        orphan_kext.mkdir()
        with self.assertRaisesRegex(ValueError, "Unreferenced EFI entries"):
            builder.validate_efi(self.source)

    def test_public_build_clears_private_identity(self):
        builder.build_efi(self.source, self.output, builder.public_smbios())
        actual = builder.read_plist(self.output / "OC/config.plist")["PlatformInfo"]["Generic"]
        self.assertEqual(actual["SystemProductName"], "MacBookPro16,1")
        self.assertEqual(actual["SystemSerialNumber"], "")
        self.assertEqual(actual["MLB"], "")
        self.assertEqual(actual["SystemUUID"], "")
        self.assertEqual(actual["ROM"], b"")

    def test_auto_rom_fills_missing_rom_dynamically(self):
        path = self.source.parent / "smbios_no_rom.plist"
        partial = {k: v for k, v in self.smbios.items() if k != "ROM"}
        self.write_plist(path, partial)
        with patch.object(builder, "detect_local_rom", return_value=bytes.fromhex("aabbccddeeff")):
            loaded = builder.load_smbios(path, auto_rom=True)
        self.assertEqual(loaded["ROM"], bytes.fromhex("aabbccddeeff"))

    def test_detect_local_rom_parses_ifconfig_or_falls_back(self):
        fake = subprocess.CompletedProcess(["ifconfig", "en0"], 0, "en0: flags=8863\n\tether 12:34:56:78:9a:bc\n", "")
        with patch.object(builder.subprocess, "run", return_value=fake):
            self.assertEqual(builder.detect_local_rom(("en0",)), bytes.fromhex("123456789abc"))
        empty = subprocess.CompletedProcess(["ifconfig", "en0"], 1, "", "")
        with patch.object(builder.subprocess, "run", return_value=empty):
            fallback = builder.detect_local_rom(("en0",))
            self.assertEqual(len(fallback), 6)
            self.assertEqual(fallback[0] & 0x03, 0x02)  # locally administered unicast

    def test_repo_efi_template_has_no_disabled_kexts_or_missing_dsl(self):
        dsl_stems = {path.stem for path in (builder.REPO / "ACPI").glob("*.dsl")}
        self.assertTrue(dsl_stems, "Expected ACPI .dsl sources in repository")
        efi_dir = builder.REPO / "EFI"
        if not efi_dir.is_dir():
            self.skipTest("Release EFI directory not present locally")
        config = builder.validate_efi(efi_dir)
        disabled_kexts = [entry["BundlePath"] for entry in config["Kernel"]["Add"] if not entry.get("Enabled")]
        self.assertEqual(disabled_kexts, [])
        aml_stems = {path.stem for path in (efi_dir / "OC/ACPI").glob("*.aml")}
        self.assertTrue(aml_stems.issubset(dsl_stems), f"Missing DSL for: {aml_stems - dsl_stems}")


if __name__ == "__main__":
    unittest.main()
