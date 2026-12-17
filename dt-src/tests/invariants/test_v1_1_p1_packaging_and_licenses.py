"""Red-team invariant tests for P1 packaging, repo hygiene, NSIS, notices, signing, portable mode, and U4 license policy."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
DT_SRC = REPO_ROOT / "dt-src"
SCRIPTS_DIR = DT_SRC / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import check_licenses  # noqa: E402
import check_repo_hygiene  # noqa: E402


@pytest.mark.parametrize(
    "suffix",
    [
        ".onnx",
        ".exe",
        ".dll",
        ".dylib",
        ".so",
        ".msi",
        ".dmg",
        ".AppImage",
        ".GGUF",
        ".OPUS",
        ".BIN",
        ".SAFETENSORS",
    ],
)
def test_check_repo_hygiene_blocks_forbidden_binaries(suffix: str) -> None:
    assert check_repo_hygiene.violation(f"dt-src/payload/artifact{suffix}") == "forbidden binary artifact"
    assert check_repo_hygiene.main() == 0


def test_plan_b_installer_zero_hkuds_residue_hkcu_uri_pdf_and_model_preservation() -> None:
    setup_ui = DT_SRC / "apps" / "desktop" / "platforms" / "windows-x64" / "setup-ui"
    setup_cs = (setup_ui / "LucernSetup.cs").read_text(encoding="utf-8")
    uninst_cs = (setup_ui / "LucernUninstaller.cs").read_text(encoding="utf-8")
    build_mjs = (setup_ui / "build-installer.mjs").read_text(encoding="utf-8")

    for src in (setup_cs, uninst_cs, build_mjs):
        assert "hkuds" not in src.lower()

    assert '[assembly: AssemblyCompany("Lucern Project")]' in build_mjs
    assert '[assembly: AssemblyCopyright("Copyright Lucern Project. Licensed under Apache-2.0.")]' in build_mjs
    assert 'unKey.SetValue("Publisher", "Lucern Project", RegistryValueKind.String);' in setup_cs

    # No-UAC URI scheme & non-hijacking .pdf OpenWith association install & uninstall cleanup
    assert 'public const string RegScheme = @"Software\\Classes\\lucern";' in setup_cs
    assert 'sch.SetValue("", "URL:Lucern Protocol", RegistryValueKind.String);' in setup_cs
    assert 'sch.SetValue("URL Protocol", "", RegistryValueKind.String);' in setup_cs
    assert 'public const string RegPdfProgId = @"Software\\Classes\\Lucern.PDF";' in setup_cs
    assert 'public const string RegPdfExtOpenWith = @"Software\\Classes\\.pdf\\OpenWithProgids";' in setup_cs
    assert "DeleteRegTree(RegScheme);" in uninst_cs
    assert "DeleteRegTree(RegPdfProgId);" in uninst_cs
    assert 'DeleteRegValue(RegPdfExtOpenWith, "Lucern.PDF");' in uninst_cs

    # Unchecked-by-default data & model deletion checkboxes + safe preservation of model_cache
    assert "_cbData = new CheckBox" in uninst_cs
    assert "_cbModels = new CheckBox" in uninst_cs
    assert uninst_cs.count("IsChecked = false") >= 2
    assert 'string modelCacheDir = Path.Combine(wsDataDir, "model_cache");' in uninst_cs
    assert "if (deleteModelCache)" in uninst_cs
    assert 'if (string.Equals(name, "model_cache", StringComparison.OrdinalIgnoreCase)) continue;' in uninst_cs


def test_notices_and_third_party_notices_parity() -> None:
    root_notice = (REPO_ROOT / "NOTICE").read_text(encoding="utf-8")
    sub_notice = (DT_SRC / "NOTICE").read_text(encoding="utf-8")
    assert "HKUDS/DeepTutor" in root_notice
    assert "Apache License, Version 2.0" in root_notice
    assert "Data Intelligence Lab, The University of Hong Kong" in root_notice
    assert root_notice == sub_notice

    root_tpn = (REPO_ROOT / "THIRD_PARTY_NOTICES.md").read_bytes()
    sub_tpn = (DT_SRC / "THIRD_PARTY_NOTICES.md").read_bytes()
    assert root_tpn == sub_tpn

    tpn_text = root_tpn.decode("utf-8")
    for token in (
        "U4-WINDOWS-CPP-RUNTIME",
        "Visual Studio Redistributable",
        "msvcp140.dll",
        "U4-LXML-GNU-ICONV",
        "win-iconv",
    ):
        assert token in tpn_text


def test_sign_windows_unsigned_zero_block_exits_0_and_writes_sha256sums(tmp_path: Path) -> None:
    sign_script = DT_SRC / "apps" / "desktop" / "scripts" / "sign-windows.mjs"
    setup_exe = tmp_path / "Lucern-Setup.exe"
    portable_zip = tmp_path / "Lucern-Portable.zip"
    sums_file = tmp_path / "SHA256SUMS.txt"
    setup_exe.write_bytes(b"MZ-synthetic-setup-payload")
    portable_zip.write_bytes(b"PK-synthetic-portable-payload")

    clean_env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in {
            "WINDOWS_SIGN_PFX",
            "WINDOWS_SIGN_PASSWORD",
            "WINDOWS_SIGN_THUMBPRINT",
            "AZURE_SIGNING_ENDPOINT",
            "AZURE_SIGNING_ACCOUNT",
            "AZURE_SIGNING_PROFILE",
        }
    }
    proc = subprocess.run(
        ["node", str(sign_script), "--sha256sums", str(sums_file), str(setup_exe), str(portable_zip)],
        env=clean_env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "unsigned release mode" in proc.stdout
    assert sums_file.is_file()

    lines = [line for line in sums_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 2
    expected = {
        setup_exe.name: hashlib.sha256(setup_exe.read_bytes()).hexdigest(),
        portable_zip.name: hashlib.sha256(portable_zip.read_bytes()).hexdigest(),
    }
    for line in lines:
        digest_hex, fname = line.split("  ", 1)
        assert re.fullmatch(r"[0-9a-f]{64}", digest_hex)
        assert expected[fname] == digest_hex


def test_resolve_desktop_user_root_portable_writable_vs_readonly(tmp_path: Path) -> None:
    platform_mjs = (DT_SRC / "apps" / "desktop" / "src" / "platform.mjs").resolve()
    portable_dir = (tmp_path / "USBDrive" / "Lucern").resolve()
    appdata_dir = (tmp_path / "LocalAppData").resolve()

    script = f"""
import {{ resolveDesktopUserRoot }} from {json.dumps(platform_mjs.as_uri())};
const appData = {json.dumps(str(appdata_dir))};
const portableDir = {json.dumps(str(portable_dir))};
const writableRes = resolveDesktopUserRoot(appData, {{
  portableDir,
  exists: (p) => p.endsWith('lucern.portable'),
  isWritable: () => true,
}});
const readonlyRes = resolveDesktopUserRoot(appData, {{
  portableDir,
  exists: (p) => p.endsWith('lucern.portable'),
  isWritable: () => false,
}});
const absentRes = resolveDesktopUserRoot(appData, {{
  portableDir,
  exists: () => false,
  isWritable: () => true,
}});
console.log(JSON.stringify({{ writableRes, readonlyRes, absentRes }}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(proc.stdout)
    assert out["writableRes"] == str(portable_dir / "portable-data")
    assert out["readonlyRes"] == str(appdata_dir / "Lucern")
    assert out["absentRes"] == str(appdata_dir / "Lucern")


def test_license_policy_u4_whitelist_and_check_windows_crt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    policy = json.loads((SCRIPTS_DIR / "license-policy.json").read_text(encoding="utf-8"))
    assert isinstance(policy["u4Blocker"]["approvedWindowsEtreeSha256"], list)
    approved_crt = policy["windowsCrtReview"]["approvedAppLocalCrtSha256"]
    assert {"msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"} <= set(approved_crt.keys())

    # 1. Catch private numpy.libs/msvcp140-*.dll remaining on disk even if stripped from RECORD
    runtime_dirty = tmp_path / "rt_dirty"
    py_dirty = runtime_dirty / "python"
    private_dll = py_dirty / "Lib" / "site-packages" / "numpy.libs" / "msvcp140-deadbeef.dll"
    private_dll.parent.mkdir(parents=True)
    private_dll.write_bytes(b"MZ-private-numpy-crt")
    (py_dirty / "python.exe").write_bytes(b"MZ")

    review_dirty = check_licenses.Review(release=True, notices="Visual Studio Redistributable")
    check_licenses.check_windows_crt(runtime_dirty, "windows-x64", review_dirty)
    assert any(f.get("status") == "private-numpy-crt-present" for f in review_dirty.findings)
    assert any("private NumPy CRT DLL must be stripped" in err for err in review_dirty.errors)

    # 2. Catch unapproved App-Local CRT DLL in runtime/python/
    runtime_unapproved = tmp_path / "rt_unapproved"
    py_unapproved = runtime_unapproved / "python"
    py_unapproved.mkdir(parents=True)
    (py_unapproved / "python.exe").write_bytes(b"MZ")
    official_bytes = b"MZ-official-msvcp140-sample"
    (py_unapproved / "msvcp140.dll").write_bytes(official_bytes)

    review_unapproved = check_licenses.Review(release=True, notices="Visual Studio Redistributable")
    check_licenses.check_windows_crt(runtime_unapproved, "windows-x64", review_unapproved)
    assert any(f.get("status") == "unapproved-app-local-crt" for f in review_unapproved.findings)
    assert any("not in approvedAppLocalCrtSha256" in err for err in review_unapproved.errors)

    # 3. Whitelisted App-Local CRT DLL + notice passes cleanly
    official_sha = hashlib.sha256(official_bytes).hexdigest()
    monkeypatch.setitem(
        check_licenses.POLICY["windowsCrtReview"]["approvedAppLocalCrtSha256"],
        "msvcp140.dll",
        [official_sha],
    )
    review_ok = check_licenses.Review(release=True, notices="Microsoft Visual Studio Redistributable")
    check_licenses.check_windows_crt(runtime_unapproved, "windows-x64", review_ok)
    assert not review_ok.errors
    assert "pkg:generic/Microsoft-VC-Redist-msvcp140@sha256-" + official_sha[:12] in review_ok.components["python"]
