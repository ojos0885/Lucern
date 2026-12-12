"""Exercise the production license gate against source and assembled inventories."""

import hashlib
import json

import pytest

from scripts import check_licenses as gate


@pytest.mark.parametrize(
    "expression",
    [
        "AGPL-3.0-or-later",
        "MIT AND GPL-3.0-only",
        "LGPL-2.1-or-later",
        "SSPL-1.0",
        "BUSL-1.1",
        "LicenseRef-Proprietary",
        "Standard-no-charge",
        "UNKNOWN",
        "MIT OR",
        "(MIT OR GPL-3.0-only",
        "MIT WITH GCC-exception-3.1",
        "GPL-3.0-only WITH GCC-exception-3.1",
        "GPL-3.0-or-later WITH GCC-exception-3.0",
    ],
)
def test_hard_denies_and_malformed_expressions(expression):
    with pytest.raises(ValueError):
        gate.permitted(expression, compiler_runtime=True)


def test_and_or_with_precedence_preserves_disclosure_obligations():
    assert gate.permitted("MIT OR GPL-3.0-or-later") == set()
    assert gate.permitted("(MPL-2.0 OR Apache-2.0) AND CC-BY-4.0") == {"CC-BY-4.0"}
    assert gate.permitted("MIT OR GPL-3.0-only AND SSPL-1.0") == set()
    expression = "GPL-3.0-or-later WITH GCC-exception-3.1"
    with pytest.raises(ValueError):
        gate.permitted(expression)
    assert gate.permitted(expression, compiler_runtime=True) == {
        "OpenBLAS",
        "GCC Runtime Library Exception",
    }
    with pytest.raises(ValueError):
        gate.permitted(f"{expression} AND GPL-3.0-or-later", compiler_runtime=True)
    review = gate.Review(True, "")
    review.add(
        "python", gate.Component("generic", "GCC", "12", expression, "binary evidence", True)
    )
    assert any("missing GCC Runtime Library Exception" in message for message in review.errors)


def test_npm_override_requires_artifact_identity():
    name = "buffers"
    data = {
        "version": "0.1.1",
        "integrity": gate.POLICY["npmOverrides"]["buffers@0.1.1"]["integrity"],
    }
    assert gate.npm_license(name, data)[0] == "MIT"
    assert gate.npm_license(name, {**data, "integrity": "different"})[0] == "UNKNOWN"
    assert gate.npm_license(name, {**data, "version": "0.1.2"})[0] == "UNKNOWN"
    assert gate.npm_license(name, {**data, "license": "AGPL-3.0-only"})[0] == "AGPL-3.0-only"


def test_known_native_crt_debt_never_receives_the_gcc_exception(tmp_path, monkeypatch):
    source, runtime = make_snapshot(tmp_path)
    site = runtime / "python/Lib/site-packages"
    native = site / "numpy.libs/msvcp140-test.dll"
    native.parent.mkdir()
    native.write_bytes(b"MZ synthetic native sample")
    rule = gate.POLICY["windowsCrtReview"]
    monkeypatch.setitem(rule, "filename", native.name)
    monkeypatch.setitem(rule, "sha256", hashlib.sha256(native.read_bytes()).hexdigest())
    info = site / "numpy-1.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.4\nName: numpy\nVersion: 1\nLicense-Expression: BSD-3-Clause\n",
        encoding="utf-8",
    )
    (info / "RECORD").write_text(f"numpy.libs/{native.name},,\n", encoding="utf-8")
    rc, report = run_release(source, runtime, tmp_path)
    assert rc == 1
    assert any(rule["id"] in error for error in report["errors"])
    assert report["nativeFindings"][0]["license"] == "UNKNOWN"
    assert not report["deferred"]


def test_optional_video_exceptions_are_scoped_to_named_vendor():
    av = gate.Component("pypi", "av", "19.0.2", "LGPL-3.0-or-later", "PyAV vendor metadata")
    default = gate.Review(True, "FFmpeg")
    default.add("python", av)
    assert default.errors
    full = gate.Review(True, "FFmpeg")
    full.add("python", av, video_vendor=True)
    assert not full.errors
    third_party = gate.Component("pypi", "unrelated", "1", "LGPL-3.0-or-later", "vendor metadata")
    full.add("python", third_party, video_vendor=True)
    assert full.errors


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def make_snapshot(tmp_path, package_license="MIT"):
    source = tmp_path / "release-source"
    runtime = tmp_path / "runtime"
    requirements = source / "requirements"
    requirements.mkdir(parents=True)
    (requirements / "full.txt").write_text("samplepkg==1\n", encoding="utf-8")
    metadata_dir = runtime / "python/Lib/site-packages/samplepkg-1.dist-info"
    metadata_dir.mkdir(parents=True)
    (metadata_dir / "METADATA").write_text(
        f"Metadata-Version: 2.4\nName: samplepkg\nVersion: 1\nLicense-Expression: {package_license}\n",
        encoding="utf-8",
    )
    (runtime / "core").mkdir(parents=True)
    (runtime / "core/THIRD_PARTY_NOTICES.md").write_text("samplepkg\n", encoding="utf-8")
    (source / "THIRD_PARTY_NOTICES.md").write_text("samplepkg\n", encoding="utf-8")
    packs_dir = source / "deeptutor/learning/atlas/packs"
    intl_dir = packs_dir / "intl-open-core-v1"
    cn_dir = packs_dir / "cn-stem-10-v2"
    intl_dir.mkdir(parents=True, exist_ok=True)
    sample_asset = intl_dir / "sample_pattern.json"
    sample_asset_bytes = b'{"title": "Sample Cleanroom Pattern"}\n'
    sample_asset.write_bytes(sample_asset_bytes)
    prov_bytes = json.dumps(
        {
            "schema_version": "lucern.license_provenance.v1",
            "pack_id": "intl-open-core-v1",
            "license": "Apache-2.0",
            "cleanroom_declaration": [
                {"id": f"decl_{i}", "statement": f"Synthetic attestation {i}", "attested": True}
                for i in range(1, 7)
            ],
            "items": [
                {
                    "path": "sample_pattern.json",
                    "license": "Apache-2.0",
                    "upstream_source": "Synthetic test fixture",
                }
            ],
        },
        indent=2,
    ).encode("utf-8")
    (intl_dir / "LICENSE_PROVENANCE.json").write_bytes(prov_bytes)
    write_json(
        intl_dir / "SHA256SUMS.json",
        {
            "schema_version": "lucern.sha256sums.v1",
            "pack_id": "intl-open-core-v1",
            "algorithm": "sha256",
            "files": {
                "LICENSE_PROVENANCE.json": hashlib.sha256(prov_bytes).hexdigest(),
                "sample_pattern.json": hashlib.sha256(sample_asset_bytes).hexdigest(),
            },
        },
    )
    write_json(
        intl_dir / "pack.manifest.json",
        {
            "schema_version": "lucern.curriculum_pack.v1",
            "pack_id": "intl-open-core-v1",
            "pack_version": "1.0.0",
            "title": "Sample Open-Core Pack",
            "distribution_tier": "open_core",
            "license_spdx": "Apache-2.0",
            "license_provenance_path": "LICENSE_PROVENANCE.json",
            "sha256sums_path": "SHA256SUMS.json",
            "subjects": [],
        },
    )
    write_json(
        cn_dir / "pack.manifest.json",
        {
            "schema_version": "lucern.curriculum_pack.v1",
            "pack_id": "cn-stem-10-v2",
            "pack_version": "2.0.0",
            "title": "Sample CN Pack",
            "distribution_tier": "dual_license",
            "license_spdx": "Apache-2.0 AND LicenseRef-Lucern-CN-Content",
            "subjects": [],
        },
    )
    write_json(
        runtime / "BUILD_INFO.json",
        {"target": "windows-x64", "python": "3.12.13", "bundleProfile": "lean"},
    )
    record = {"name": "sample-web", "version": "1.0.0", "license": "MIT"}
    write_json(
        source / "web/package-lock.json",
        {
            "packages": {
                "": {"dependencies": {"sample-web": "1.0.0"}},
                "node_modules/sample-web": record,
            }
        },
    )
    write_json(source / "apps/desktop/package-lock.json", {"packages": {"": {}}})
    write_json(source / "apps/desktop/package.json", {"name": "sample-desktop", "version": "1.0.0"})
    write_json(runtime / "web/node_modules/sample-web/package.json", record)
    (runtime / "web/server.js").write_text("module.exports = {}", encoding="utf-8")
    return source, runtime


def run_release(source, runtime, tmp_path):
    report = tmp_path / "report.json"
    rc = gate.main(
        [
            "--source-root",
            str(source),
            "--runtime",
            str(runtime),
            "--target",
            "windows-x64",
            "--report",
            str(report),
            "--sbom-dir",
            str(tmp_path / "sbom"),
        ]
    )
    return rc, json.loads(report.read_text(encoding="utf-8"))


def test_real_runtime_directories_drive_gate_and_nonempty_cyclonedx(tmp_path):
    source, runtime = make_snapshot(tmp_path)
    rc, report = run_release(source, runtime, tmp_path)
    assert rc == 0
    assert report["releaseApproved"] is True
    assert report["deferred"] == []
    for layer, expected in (
        ("python", "pkg:pypi/samplepkg@1"),
        ("web", "pkg:npm/sample-web@1.0.0"),
    ):
        doc = json.loads((tmp_path / f"sbom/sbom-{layer}.cdx.json").read_text(encoding="utf-8"))
        assert doc["specVersion"] == "1.5"
        assert doc["components"][0]["purl"] == expected
        assert doc["dependencies"][0]["dependsOn"] == [expected]
    write_json(
        runtime / "web/node_modules/injected/package.json",
        {"name": "injected", "version": "1", "license": "AGPL-3.0-only"},
    )
    rc, report = run_release(source, runtime, tmp_path)
    assert rc == 1
    assert report["releaseApproved"] is False
    assert any("injected" in item for item in report["errors"])


@pytest.mark.parametrize("license_id", ["AGPL-3.0-only", "LicenseRef-Proprietary", "UNKNOWN"])
def test_real_runtime_rejects_unapproved_python_package(tmp_path, license_id):
    source, runtime = make_snapshot(tmp_path, package_license=license_id)
    rc, report = run_release(source, runtime, tmp_path)
    assert rc == 1
    assert any("samplepkg" in item and license_id in item for item in report["errors"])


def test_empty_runtime_does_not_fall_back_to_source(tmp_path):
    source, runtime = make_snapshot(tmp_path)
    rc, report = run_release(source, runtime / "absent", tmp_path)
    assert rc == 1
    assert report["releaseApproved"] is False
    assert report["errors"]


def test_only_physical_orphans_get_inventory_only_evidence(tmp_path):
    source, runtime = make_snapshot(tmp_path)
    lock_path = source / "web/package-lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    lock["packages"]["node_modules/build-only-leaf"] = {
        "version": "1",
        "license": "MIT",
        "devOptional": True,
    }
    write_json(lock_path, lock)
    item = {"name": "physical-only", "version": "1", "license": "MIT"}
    write_json(runtime / "web/node_modules/physical-only/package.json", item)
    rc, report = run_release(source, runtime, tmp_path)
    assert rc == 0
    assert any("build-only-leaf" in text for text in report["excluded"])
    bom = json.loads((tmp_path / "sbom/sbom-web.cdx.json").read_text(encoding="utf-8"))
    components = {c["name"]: c for c in bom["components"]}
    assert "build-only-leaf" not in components
    values = {p["name"]: p["value"] for p in components["physical-only"]["properties"]}
    assert values["lucern:relationship"] == "inventory-only"
    assert values["lucern:inventory-artifact"] == "node_modules/physical-only/package.json"
    assert all("pkg:npm/physical-only@1" not in d["dependsOn"] for d in bom["dependencies"])


def test_graph_preserves_pep508_extras_and_nested_npm_slot_identities(tmp_path):
    source, runtime = make_snapshot(tmp_path)
    site = runtime / "python/Lib/site-packages"
    (source / "requirements/full.txt").write_text("samplepkg[pdf]==1\n", encoding="utf-8")
    with (site / "samplepkg-1.dist-info/METADATA").open("a", encoding="utf-8") as meta:
        meta.write(
            'Requires-Dist: childpkg; extra == "pdf"\nRequires-Dist: absent; extra == "video"\n'
        )
    child = site / "childpkg-2.dist-info"
    child.mkdir()
    (child / "METADATA").write_text(
        "Metadata-Version: 2.4\nName: childpkg\nVersion: 2\nLicense-Expression: MIT\n",
        encoding="utf-8",
    )

    def package(version, **fields):
        return {"version": version, "license": "MIT", **fields}

    records = {
        "": {
            "dependencies": {"sample-web": "1.0.0", "other": "1", "alias-slot": "npm:actual-pkg@1"}
        },
        "node_modules/sample-web": package("1.0.0", dependencies={"shared": "2"}),
        "node_modules/other": package("1", dependencies={"shared": "1"}),
        "node_modules/shared": package("1"),
        "node_modules/sample-web/node_modules/shared": package("2"),
        "node_modules/alias-slot": package("1", name="actual-pkg"),
    }
    write_json(source / "web/package-lock.json", {"packages": records})
    assert run_release(source, runtime, tmp_path)[0] == 0

    def edges(layer):
        sbom = json.loads((tmp_path / f"sbom/sbom-{layer}.cdx.json").read_text(encoding="utf-8"))
        return {d["ref"]: set(d["dependsOn"]) for d in sbom["dependencies"]}

    py = edges("python")
    assert py["lucern-python"] == {"pkg:pypi/samplepkg@1"}
    assert py["pkg:pypi/samplepkg@1"] == {"pkg:pypi/childpkg@2"}
    web = edges("web")
    assert web["lucern-web"] == {
        "pkg:npm/sample-web@1.0.0",
        "pkg:npm/other@1",
        "pkg:npm/actual-pkg@1",
    }
    assert web["pkg:npm/sample-web@1.0.0"] == {"pkg:npm/shared@2"}
    assert web["pkg:npm/other@1"] == {"pkg:npm/shared@1"}


def test_sharp_remains_blocked_when_transitive_and_missing_metadata(tmp_path):
    source, runtime = make_snapshot(tmp_path)
    (runtime / "web/node_modules/sample-web/node_modules/@img/sharp-libvips-test").mkdir(
        parents=True
    )
    rc, report = run_release(source, runtime, tmp_path)
    assert rc == 1
    assert any(
        "forbidden native package @img/sharp-libvips-test" in item for item in report["errors"]
    )


def test_static_link_detection_checks_both_complete_tables_and_blocks_real_gate(
    tmp_path, monkeypatch
):
    source, runtime = make_snapshot(tmp_path)
    sites = runtime / "python/Lib/site-packages"
    native = sites / "lxml/etree.cp312-win_amd64.pyd"
    native.parent.mkdir()
    data = [b"table-one-encoded-data", b"table-two-encoded-data"]

    def rule(block):
        return {
            "name": block[:9].decode(),
            "prefix": block[:8].hex(),
            "length": len(block),
            "sha256": hashlib.sha256(block).hexdigest(),
        }

    monkeypatch.setitem(gate.POLICY["u4Blocker"], "tables", [rule(block) for block in data])
    # Short mentions of libiconv also appear in benign Python extension docstrings.
    native.write_bytes(b"MZ libiconv " + data[0] + data[1][:-1] + b"x")
    assert gate.iconv_tables(native.read_bytes()) == ["table-one"]
    native.write_bytes(b"MZ libiconv " + b"xx".join(data))
    info = sites / "lxml-6.2.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(
        "Metadata-Version: 2.4\nName: lxml\nVersion: 6.2.0\nLicense-Expression: BSD-3-Clause\n",
        encoding="utf-8",
    )
    (info / "RECORD").write_text("lxml/etree.cp312-win_amd64.pyd,,\n", encoding="utf-8")
    rc, report = run_release(source, runtime, tmp_path)
    assert rc == 1
    assert report["releaseApproved"] is False
    assert any("embedded-gnu-libiconv" in item for item in report["errors"])
    assert report["nativeFindings"][0]["matchedTables"] == ["table-one", "table-two"]
    before_release = gate.Review(False, "")
    gate.check_lxml_binary(native, "windows-x64", before_release)
    assert before_release.findings[0]["status"] == "embedded-gnu-libiconv"
    assert not before_release.errors


def test_source_scan_never_approves_a_release_but_reports_each_deferred_item(tmp_path, monkeypatch):
    source, runtime = make_snapshot(tmp_path)
    installed = list(gate.installed_python(runtime))
    monkeypatch.setattr(gate, "installed_python", lambda _: iter(installed))
    report = tmp_path / "source.json"
    assert gate.main(["--source-root", str(source), "--report", str(report)]) == 0
    result = json.loads(report.read_text(encoding="utf-8"))
    assert result["releaseApproved"] is False
    assert {item["id"] for item in result["deferred"]} == {
        "U4-LXML-GNU-ICONV",
        "U4-WINDOWS-CPP-RUNTIME",
    }


def test_full_profile_scans_optional_video_vendor_and_checks_av_inside_loop(tmp_path):
    """D1 regression: full profile never hits NameError on runtime and checks av even when other packages sort after it."""
    source, runtime = make_snapshot(tmp_path)
    (source / "requirements/video-local.txt").write_text("av==19.0.2\nyt-dlp==2026.10.26\n", encoding="utf-8")
    (runtime / "core/THIRD_PARTY_NOTICES.md").write_text("samplepkg\nFFmpeg\n", encoding="utf-8")
    (source / "THIRD_PARTY_NOTICES.md").write_text("samplepkg\nFFmpeg\n", encoding="utf-8")
    write_json(
        runtime / "BUILD_INFO.json",
        {
            "target": "windows-x64",
            "python": "3.12.13",
            "bundleProfile": "full",
            "includedLocalAsr": True,
        },
    )
    vendor = runtime / "python/Lib/site-packages/deeptutor_video_vendor"
    av_info = vendor / "av-19.0.2.dist-info"
    av_info.mkdir(parents=True)
    (av_info / "METADATA").write_text(
        "Metadata-Version: 2.4\nName: av\nVersion: 19.0.2\nLicense-Expression: LGPL-3.0-or-later\n",
        encoding="utf-8",
    )
    av_libs = vendor / "av/av.libs"
    av_libs.mkdir(parents=True)
    (av_libs / "avcodec-61.dll").write_bytes(b"MZ synthetic avcodec")
    (av_info / "RECORD").write_text("av/av.libs/avcodec-61.dll,,\n", encoding="utf-8")
    yt_info = vendor / "yt_dlp-2026.10.26.dist-info"
    yt_info.mkdir(parents=True)
    (yt_info / "METADATA").write_text(
        "Metadata-Version: 2.4\nName: yt-dlp\nVersion: 2026.10.26\nLicense-Expression: Unlicense\n",
        encoding="utf-8",
    )

    rc, report = run_release(source, runtime, tmp_path)
    assert rc == 0, report["errors"]
    assert report["releaseApproved"] is True

    # Adding libx264 inside av must still be caught even though yt-dlp sorts after av.
    (av_libs / "libx264-164.dll").write_bytes(b"MZ synthetic libx264")
    (av_info / "RECORD").write_text("av/av.libs/libx264-164.dll,,\n", encoding="utf-8")
    rc_bad, report_bad = run_release(source, runtime, tmp_path)
    assert rc_bad == 1
    assert any("libx264" in err for err in report_bad["errors"])
