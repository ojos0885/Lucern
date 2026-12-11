"""Check the lean distribution policy and emit CycloneDX 1.5 inventories.

Source scans resolve the current platform's installed requirements/full.txt closure.
A release scan checks the files in an assembled runtime before it is sealed.
"""

from __future__ import annotations

import argparse
import base64
from collections import deque
from dataclasses import dataclass, field, replace
import fnmatch
import hashlib
import importlib.metadata as metadata
import json
from pathlib import Path
import platform
import re
import sys
from urllib.parse import quote

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]
POLICY = json.loads((Path(__file__).with_name("license-policy.json")).read_text("utf-8"))


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Component:
    ecosystem: str
    name: str
    version: str
    license: str
    source: str
    # Only the native scanner constructs compiler-runtime components.
    compiler_runtime: bool = False
    hashes: tuple[tuple[str, str], ...] = ()

    @property
    def ref(self) -> str:
        name = "/".join(quote(part, safe="") for part in self.name.split("/"))
        return f"pkg:{self.ecosystem}/{name}@{quote(self.version, safe='')}"

    def cyclone(self) -> dict:
        record = {
            "type": "library",
            "name": self.name,
            "version": self.version,
            "purl": self.ref,
            "bom-ref": self.ref,
            "properties": [{"name": "lucern:inventory-source", "value": self.source}],
        }
        if self.license != "UNKNOWN":
            record["licenses"] = [{"expression": self.license}]
        if self.hashes:
            record["hashes"] = [{"alg": alg, "content": value} for alg, value in self.hashes]
        return record


@dataclass
class Review:
    release: bool
    notices: str
    errors: list[str] = field(default_factory=list)
    deferred: list[dict] = field(default_factory=list)
    excluded: list[str] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)
    components: dict[str, dict[str, Component]] = field(
        default_factory=lambda: {"python": {}, "web": {}}
    )
    edges: dict[str, dict[str, set[str]]] = field(default_factory=lambda: {"python": {}, "web": {}})
    unresolved: dict[str, set[str]] = field(default_factory=dict)
    artifacts: dict[str, str] = field(default_factory=dict)

    def depends(self, layer: str, parent: str, child: str) -> None:
        if parent != child:
            self.edges[layer].setdefault(parent, set()).add(child)

    def add(self, layer: str, component: Component, *, video_vendor: bool = False) -> None:
        previous = self.components[layer].get(component.ref)
        if previous and previous.license != component.license:
            self.errors.append(f"{component.ref}: contradictory license declarations")
        optional = video_vendor and component.name in POLICY["optionalProfiles"]["video-local"]
        if component.name.lower() in POLICY["denyPackage"] and not optional:
            self.errors.append(f"{component.ref}: forbidden in the default distribution")
        try:
            notices = permitted(component.license, component.compiler_runtime, optional=optional)
        except ValueError as exc:
            self.errors.append(f"{component.ref}: {exc}")
        else:
            for label in notices:
                expected = component.name if label in POLICY["mandatoryNotice"] else label
                if expected.casefold() not in self.notices.casefold():
                    self.errors.append(
                        f"{component.ref}: missing {expected} in THIRD_PARTY_NOTICES.md"
                    )
        if previous is None:
            self.components[layer][component.ref] = component
        elif component.source != previous.source and component.source not in previous.source:
            self.components[layer][component.ref] = replace(
                previous, source=f"{previous.source}; {component.source}"
            )


def permitted(
    expression: str, compiler_runtime: bool = False, *, optional: bool = False
) -> frozenset[str]:
    """Parse SPDX including precedence. Every accepted AND branch must pass policy."""
    tokens = re.findall(r"\(|\)|[^\s()]+", expression)
    position = 0

    def peek() -> str | None:
        return tokens[position] if position < len(tokens) else None

    def primary() -> frozenset[str] | None:
        nonlocal position
        atom = peek()
        if atom is None or atom in {"AND", "OR", "WITH", ")"}:
            raise ValueError(f"invalid license expression {expression!r}")
        position += 1
        if atom == "(":
            result = either()
            if peek() != ")":
                raise ValueError(f"unbalanced license expression {expression!r}")
            position += 1
            return result
        if peek() == "WITH":
            position += 1
            exception = peek()
            if exception is None or exception in {"AND", "OR", "WITH", "(", ")"}:
                raise ValueError(f"missing SPDX exception in {expression!r}")
            position += 1
            gcc = POLICY["gccRuntime"]
            if compiler_runtime and f"{atom} WITH {exception}" == gcc["expression"]:
                return frozenset(gcc["notices"])
            return None
        if atom in POLICY["allow"]:
            return frozenset()
        if optional and atom in {
            "LGPL-2.1-only",
            "LGPL-2.1-or-later",
            "LGPL-3.0-only",
            "LGPL-3.0-or-later",
        }:
            return frozenset(["FFmpeg"])
        if atom in POLICY["mandatoryNotice"]:
            return frozenset([atom])
        return None

    def both() -> frozenset[str] | None:
        nonlocal position
        result = primary()
        while peek() == "AND":
            position += 1
            right = primary()
            result = result | right if result is not None and right is not None else None
        return result

    def either() -> frozenset[str] | None:
        nonlocal position
        result = both()
        while peek() == "OR":
            position += 1
            right = both()
            if right is not None and (result is None or len(right) < len(result)):
                result = right
        return result

    allowed = either()
    if position != len(tokens) or allowed is None:
        raise ValueError(f"license denied or unreviewed: {expression!r}")
    return allowed


def normalized_license(value: str) -> str:
    value = value.strip()
    aliases = {key.casefold(): term for key, term in POLICY["aliases"].items()}
    # npm's documented non-SPDX alternative remains an unapproved LicenseRef.
    value = re.sub(r"\bSEE LICENSE IN [\w.-]+", "LicenseRef-SeeLicenseFile", value)
    return aliases.get(value.casefold(), value) or "UNKNOWN"


def requirements(path: Path, visited: set[Path] | None = None):
    if visited is None:
        visited = set()
    path = path.resolve()
    if path in visited:
        return
    visited.add(path)
    for line in path.read_text("utf-8-sig").splitlines():
        value = line.split("#", 1)[0].strip()
        if value.startswith("-r "):
            yield from requirements(path.parent / value[3:].strip(), visited)
        elif value:
            yield Requirement(value)


def python_closure(
    roots, installed, environment, review: Review, *, parent_ref: str | None = "lucern-python"
):
    queue = deque((req, "", parent_ref) for req in roots)
    visited = set()
    names = set()
    while queue:
        req, extra, parent = queue.popleft()
        if req.marker and not req.marker.evaluate({**environment, "extra": extra}):
            continue
        name = canonicalize_name(req.name)
        spec = installed.get(name)
        if spec is None:
            review.errors.append(f"missing Python runtime dependency: {req}")
            continue
        if req.specifier and not req.specifier.contains(spec.version, prereleases=True):
            review.errors.append(f"Python {name}=={spec.version} does not satisfy {req}")
        names.add(name)
        ref = f"pkg:pypi/{name}@{quote(spec.version, safe='')}"
        if parent is not None:
            review.depends("python", parent, ref)
        for active in ("", *sorted(req.extras)):
            if (name, active) in visited:
                continue
            visited.add((name, active))
            queue.extend((Requirement(item), active, ref) for item in (spec.requires or []))
    return names


def meta_license_files(dist):
    for member in dist.files or ():
        path = member.as_posix()
        if ".dist-info/" in path and re.search(
            r"/(?:licen[cs]es?|copying)(?:[./_-]|$)", path, re.I
        ):
            yield path, Path(dist.locate_file(member))


def bsd_license(data: str) -> str | None:
    text = " ".join(re.sub(r"(?m)^\s*#\s*", " ", data.lower()).split())
    if "redistribution and use in source and binary forms" not in text:
        return None
    if (
        "this list of conditions" not in text
        or "this disclaimer" not in text
        and "following disclaimer" not in text
    ):
        return None
    if "all advertising materials" in text:
        return None
    if "endorse or promote" in text and "without specific prior written permission" in text:
        return "BSD-3-Clause"
    if "bsd 2-clause" in text or "bsd-2-clause" in text:
        return "BSD-2-Clause"
    return None


def python_license(dist, name: str) -> tuple[str, str]:
    info = dist.metadata
    if expr := info.get("License-Expression"):
        return normalized_license(expr), "METADATA License-Expression"
    header = info.get("License", "").strip()
    key = f"{name}@{dist.version}"
    review = POLICY["pythonOverrides"].get(key)
    if review and header == review["declaration"]:
        files = list(meta_license_files(dist))
        for suffix, sha in review["files"].items():
            if not any(
                member.endswith("/" + suffix)
                and file.is_file()
                and digest(file.read_bytes()) == sha
                for member, file in files
            ):
                return "UNKNOWN", f"{key} license evidence differs from reviewed files"
        return review["license"], review["evidence"]
    classifiers = [
        field.split(" :: ")[-1]
        for field in info.get_all("Classifier", [])
        if field.startswith("License :: ") and not field.endswith("Approved")
    ]
    if any(
        re.search("proprietary|commercial|GPL|general public license", c, re.I) for c in classifiers
    ):
        return "UNKNOWN", "conflicting or restricted legacy License classifiers"
    is_bsd = header.lower().startswith("bsd") or (not header and classifiers == ["BSD License"])
    if is_bsd:
        for _, file in meta_license_files(dist):
            if file.is_file() and (term := bsd_license(file.read_text("utf-8", errors="replace"))):
                return term, "verified BSD redistribution terms"
    if header:
        if len(header) > 170 and "permission is hereby granted, free of charge" in header.lower():
            if re.match(r"(?is)^\s*(?:the )?mit license(?:\s|\()", header):
                return "MIT", "MIT grant in METADATA"
        return normalized_license(header), "METADATA License"
    if len(classifiers) == 1:
        return normalized_license(classifiers[0]), "METADATA License classifier"
    return "UNKNOWN", "missing or ambiguous Python license metadata"


def iconv_tables(binary: bytes) -> list[str]:
    matches = []
    for rule in POLICY["u4Blocker"]["tables"]:
        start = 0
        prefix = bytes.fromhex(rule["prefix"])
        while (pos := binary.find(prefix, start)) != -1:
            if digest(binary[pos : pos + rule["length"]]) == rule["sha256"]:
                matches.append(rule["name"])
                break
            start = pos + len(prefix)
    return matches


def check_lxml_binary(path: Path, target: str, review: Review, parent: str | None = None) -> None:
    blocker = POLICY["u4Blocker"]
    binary = path.read_bytes()
    sha = digest(binary)
    # The matched blocks are whole compiled tables from the upstream static build.
    # Standalone strings such as "libiconv" also occur in docstrings and are insufficient.
    tables = iconv_tables(binary)
    approved = {h.lower() for h in blocker.get("approvedWindowsEtreeSha256", [])}
    detected = sha == blocker["referenceEtreeSha256"] or len(tables) >= 2
    unknown = target == "windows-x64" and sha.lower() not in approved
    if not (detected or unknown):
        if target == "windows-x64" and "win-iconv" not in review.notices.casefold() and review.release:
            review.errors.append(f"{blocker['id']}: missing win-iconv in THIRD_PARTY_NOTICES.md")
        return
    status = "embedded-gnu-libiconv" if detected else "windows-implementation-unverified"
    finding = {
        "id": blocker["id"],
        "target": target,
        "file": path.name,
        "sha256": sha,
        "matchedTables": tables,
        "status": status,
        "license": blocker["license"] if detected else "UNKNOWN",
        "resolution": blocker["resolution"],
    }
    review.findings.append(finding)
    if detected:
        component = Component(
            "generic",
            "GNU-libiconv",
            "build-" + sha[:16],
            blocker["license"],
            f"Embedded in {path.name}; {blocker['id']}; sha256:{sha}",
        )
        review.components["python"][component.ref] = component
        review.artifacts[component.ref] = "lxml/" + path.name
        if parent is not None:
            review.depends("python", parent, component.ref)
    if review.release:
        review.errors.append(f"{blocker['id']}: {target}/{path.name}: {status}; release blocked")


def inspect_native(dist, name: str, target: str, review: Review) -> None:
    parent = f"pkg:pypi/{name}@{quote(dist.version, safe='')}"
    if name == "lxml":
        etrees = [
            Path(dist.locate_file(f))
            for f in dist.files or ()
            if re.match(r"^lxml/etree(?:[.][^/]*)?[.](?:pyd|so)$", f.as_posix())
        ]
        if not etrees:
            review.errors.append("lxml: compiled etree implementation absent from wheel RECORD")
        for file in etrees:
            check_lxml_binary(file, target, review, parent)
    if name != "numpy":
        return
    libs = [
        (f, Path(dist.locate_file(f)))
        for f in dist.files or ()
        if re.search(
            r"(?:numpy[./]libs/|/\.dylibs/)[^/]+[.](?:so(?:[.]\d+)*|dll|dylib)$", f.as_posix(), re.I
        )
    ]
    if not libs:
        return
    licenses = "\n".join(
        path.read_text("utf-8", errors="replace")
        for _, path in meta_license_files(dist)
        if path.is_file()
    )
    sections = re.findall(
        r"(?m)^Name: ([^\n]+)\nFiles: ([^\n]+)\n(?:[^\n]+\n){0,6}?License: ([^\n]+)", licenses
    )
    for member, path in libs:
        if not path.is_file():
            if path.name.lower().startswith("msvcp140-") and path.suffix.lower() == ".dll":
                review.errors.append(
                    f"{POLICY['windowsCrtReview']['id']}: {member}: listed in numpy RECORD but missing on disk"
                )
            else:
                review.errors.append(
                    f"{member}: missing native library referenced in numpy RECORD"
                )
            continue
        binary = path.read_bytes()
        sha = digest(binary)
        provenance = f"numpy=={dist.version} RECORD {member} sha256:{sha}"
        identity = "build-" + sha[:16]
        bound = [
            (lib, expression.strip())
            for lib, files, expression in sections
            if any(
                fnmatch.fnmatchcase(member.as_posix(), pattern.replace("\\", "/"))
                for pattern in files.split()
            )
        ]
        if not bound:
            crt = POLICY["windowsCrtReview"]
            is_private_crt = (path.name == crt["filename"] and sha == crt["sha256"]) or (
                path.name.lower().startswith("msvcp140-") and path.suffix.lower() == ".dll"
            )
            if is_private_crt:
                review.findings.append(
                    {
                        "id": crt["id"],
                        "file": str(member),
                        "sha256": sha,
                        "status": "unknown-redistribution-terms",
                        "license": "UNKNOWN",
                    }
                )
                component = Component(
                    "generic",
                    "Microsoft-MSVC-runtime",
                    identity,
                    "UNKNOWN",
                    f"{provenance}; {crt['id']}",
                    hashes=(("SHA-256", sha),),
                )
                review.components["python"][component.ref] = component
                review.artifacts[component.ref] = member.as_posix()
                review.depends("python", parent, component.ref)
                if review.release:
                    review.errors.append(f"{crt['id']}: {member}: unapproved native redistribution")
            else:
                review.errors.append(
                    f"{member}: no matching native license record for shipped NumPy library"
                )
        for lib, expression in bound:
            # The exception applies only to a GCC runtime entry tied to this actual binary.
            compiler = lib.strip().casefold() in {
                "gcc runtime library",
                "gcc runtime library libgfortran",
            } and bool(re.search(rb"libgfortran|_gfortran_", binary, re.I))
            label = "GNU-Fortran-runtime" if compiler else lib.strip().replace(" ", "-")
            component = Component("generic", label, identity, expression, provenance, compiler)
            review.add("python", component)
            review.artifacts[component.ref] = member.as_posix()
            review.depends("python", parent, component.ref)


def check_windows_crt(runtime: Path, target: str, review: Review) -> None:
    if target != "windows-x64":
        return
    py_dir = runtime / "python"
    if not py_dir.is_dir():
        return
    crt = POLICY["windowsCrtReview"]
    # Catch any private NumPy msvcp140-*.dll remaining on disk even if stripped from RECORD.
    recorded_crt_files = {
        f.get("file") for f in review.findings if f.get("id") == crt["id"]
    }
    for stray in sorted(py_dir.glob("**/numpy.libs/msvcp140-*.dll")):
        rel = stray.relative_to(py_dir).as_posix()
        sha = digest(stray.read_bytes())
        if rel not in recorded_crt_files and not any(
            str(item).endswith(stray.name) for item in recorded_crt_files
        ):
            review.findings.append(
                {
                    "id": crt["id"],
                    "target": target,
                    "file": rel,
                    "sha256": sha,
                    "status": "private-numpy-crt-present",
                    "license": "UNKNOWN",
                }
            )
            if review.release:
                review.errors.append(
                    f"{crt['id']}: {rel}: private NumPy CRT DLL must be stripped"
                )

    approved_map = {
        k.lower(): {h.lower() for h in v}
        for k, v in crt.get("approvedAppLocalCrtSha256", {}).items()
    }
    crt_pattern = re.compile(
        r"^(?:msvcp140|vcruntime140|concrt140|vcomp140).*\.dll$", re.I
    )
    for entry in sorted(py_dir.iterdir()):
        if not entry.is_file():
            continue
        lower_name = entry.name.lower()
        if lower_name not in approved_map and not crt_pattern.match(entry.name):
            continue
        sha = digest(entry.read_bytes())
        allowed_hashes = approved_map.get(lower_name, set())
        if sha.lower() not in allowed_hashes:
            review.findings.append(
                {
                    "id": crt["id"],
                    "target": target,
                    "file": entry.name,
                    "sha256": sha,
                    "status": "unapproved-app-local-crt",
                    "license": "UNKNOWN",
                }
            )
            if review.release:
                review.errors.append(
                    f"{crt['id']}: {entry.name}: App-Local CRT SHA-256 {sha} is not in approvedAppLocalCrtSha256"
                )
        else:
            if (
                "visual studio" not in review.notices.casefold()
                and "redistributable" not in review.notices.casefold()
            ):
                review.errors.append(
                    f"{crt['id']}: missing Visual Studio Redistributable notice in THIRD_PARTY_NOTICES.md"
                )
            component = Component(
                "generic",
                f"Microsoft-VC-Redist-{entry.stem}",
                f"sha256-{sha[:12]}",
                "LicenseRef-Microsoft-VS-Redistributable",
                f"App-Local {entry.name}; {crt['id']}; sha256:{sha}",
                hashes=(("SHA-256", sha),),
            )
            review.components["python"][component.ref] = component
            review.artifacts[component.ref] = f"python/{entry.name}"

    if (py_dir / "python.exe").is_file() and not any(
        (py_dir / name).is_file() for name in ("msvcp140.dll", "MSVCP140.dll")
    ):
        review.findings.append(
            {
                "id": crt["id"],
                "target": target,
                "file": "msvcp140.dll",
                "sha256": "",
                "status": "missing-app-local-crt",
                "license": "UNKNOWN",
            }
        )
        if review.release:
            review.errors.append(
                f"{crt['id']}: missing App-Local official msvcp140.dll in runtime/python"
            )


def installed_python(runtime: Path | None):
    if runtime is None:
        return metadata.distributions()
    base = runtime / "python"
    candidates = [base / "Lib/site-packages", *base.glob("lib/python*/site-packages")]
    sites = [p for p in candidates if p.is_dir()]
    if not sites:
        raise ValueError("assembled runtime is missing Python site-packages")
    return metadata.distributions(path=[str(path) for path in sites])


def scan_optional_video(
    path: Path, root: Path, environment: dict, target: str, review: Review
) -> None:
    installed = {
        canonicalize_name(d.metadata["Name"]): d for d in metadata.distributions(path=[str(path)])
    }
    python_closure(
        requirements(root / "requirements/video-local.txt"), installed, environment, review
    )
    for name, dist in sorted(installed.items()):
        expression, source = python_license(dist, name)
        review.add(
            "python",
            Component("pypi", name, dist.version, expression, f"optional video vendor; {source}"),
            video_vendor=True,
        )
        inspect_native(dist, name, target, review)
    if runtime:
        check_windows_crt(runtime, target, review)
        if name == "av":
            for file in dist.files or ():
                basename = file.name.casefold()
                # The wrapper's BSD license does not cover separately distributed codecs.
                if basename.startswith(("libx264", "libx265")) and re.search(
                    r"\.(?:dll|dylib|so(?:\.\d+)*)$", basename
                ):
                    review.errors.append(
                        f"optional PyAV codec {file} needs independent redistribution review"
                    )
            if "ffmpeg" not in review.notices.casefold():
                review.errors.append("optional PyAV requires the FFmpeg third-party notice")


def scan_python(root: Path, runtime: Path | None, target: str, review: Review) -> None:
    installed = {}
    for dist in installed_python(runtime):
        name = dist.metadata["Name"]
        if not name:
            review.errors.append("installed Python distribution missing Name")
            continue
        key = canonicalize_name(name)
        if runtime and key in installed:
            review.errors.append(f"duplicate installed distribution {key}")
        installed.setdefault(key, dist)
    if not installed:
        raise ValueError("empty Python distribution inventory")
    env = default_environment()
    if runtime:
        info = json.loads((runtime / "BUILD_INFO.json").read_text("utf-8"))
        profile = info["bundleProfile"]
        if info["target"] != target or profile not in {"lean", "full"}:
            raise ValueError(
                f"expected target {target} and a recognized bundle profile in BUILD_INFO.json"
            )
        vendors = list((runtime / "python").glob("**/deeptutor_video_vendor"))
        if profile == "lean" and vendors:
            review.errors.append("optional ASR vendor payload found in lean runtime")
        if profile == "full" and (not info.get("includedLocalAsr") or len(vendors) != 1):
            raise ValueError("explicit full profile requires one separately installed video vendor")
        system = "Windows" if target == "windows-x64" else "Darwin"
        py = info["python"]
        machine = {"windows-x64": "AMD64", "macos-x64": "x86_64", "macos-arm64": "arm64"}[target]
        env.update(
            os_name="nt" if system == "Windows" else "posix",
            sys_platform="win32" if system == "Windows" else "darwin",
            platform_system=system,
            platform_machine=machine,
            python_version=".".join(py.split(".")[:2]),
            python_full_version=py,
        )
        if profile == "full":
            scan_optional_video(vendors[0], root, env, target, review)
    selected = python_closure(requirements(root / "requirements/full.txt"), installed, env, review)
    if runtime:
        python_closure(
            (Requirement(name) for name in installed.keys() - selected),
            installed,
            env,
            review,
            parent_ref=None,
        )
    for name in sorted(installed.keys() if runtime else selected):
        dist = installed[name]
        term, evidence = python_license(dist, name)
        component = Component("pypi", name, dist.version, term, evidence)
        review.add("python", component)
        if runtime:
            manifest = next(
                (
                    f.as_posix()
                    for f in dist.files or ()
                    if f.as_posix().endswith(".dist-info/METADATA")
                ),
                f"{name.replace('-', '_')}-{dist.version}.dist-info/METADATA",
            )
            if Path(dist.locate_file(manifest)).is_file():
                review.artifacts[component.ref] = manifest
        inspect_native(dist, name, target, review)
    if runtime:
        check_windows_crt(runtime, target, review)


def node_name(path: str, data: dict) -> str:
    return data.get("name") or path.rsplit("node_modules/", 1)[-1]


def npm_license(name: str, data: dict) -> tuple[str, str]:
    declared = data.get("license")
    if isinstance(declared, dict):
        declared = declared.get("type")
    if isinstance(declared, str) and declared.upper() != "UNKNOWN":
        return normalized_license(declared), "npm package license"
    override = POLICY["npmOverrides"].get(f"{name}@{data['version']}")
    if override and data.get("integrity") == override["integrity"]:
        return override["license"], override["evidence"]
    return "UNKNOWN", "missing npm license or unreviewed package integrity"


def npm_hashes(data: dict) -> tuple:
    # npm SRI is the registry tarball digest, never a hash of a transpiled bundle.
    for value in str(data.get("integrity", "")).split():
        alg, _, content = value.partition("-")
        if alg in {"sha256", "sha384", "sha512"}:
            raw = base64.b64decode(content, validate=True)
            if len(raw) * 8 != int(alg[3:]):
                raise ValueError("invalid npm integrity digest length")
            return (("SHA-" + alg[3:], raw.hex()),)
    return ()


def is_sharp(name: str) -> bool:
    return name == "sharp" or name.startswith("@img/sharp") or name == "libvips"


def node_slot(parent: str, name: str, records: dict) -> str | None:
    """Resolve a dependency's installation slot using Node's node_modules ancestry."""
    if not re.fullmatch(r"(?:@[\w.~_-]+/)?[\w.~_-]+", name) or name in {".", ".."}:
        return None
    while True:
        location = f"{parent}/node_modules/{name}" if parent else f"node_modules/{name}"
        if location in records:
            return location
        if not parent:
            return None
        parent = parent.rpartition("/node_modules/")[0]


def node_graph(records: dict, refs: dict, review: Review, roots, *, locked: bool) -> set[str]:
    pending = deque(roots)
    visited = set()
    while pending:
        path = pending.popleft()
        if path in visited:
            continue
        visited.add(path)
        parent = refs[path]
        package = records[path]
        deps = {
            **package.get("dependencies", {}),
            **package.get("optionalDependencies", {}),
            **package.get("peerDependencies", {}),
        }
        for slot, spec in deps.items():
            location = node_slot(path, slot, records)
            if location is None or location not in refs:
                optional = slot in package.get("optionalDependencies", {}) or package.get(
                    "peerDependenciesMeta", {}
                ).get(slot, {}).get("optional")
                if not optional and not is_sharp(slot):
                    review.unresolved.setdefault(parent, set()).add(slot)
                    if locked:
                        review.errors.append(
                            f"{parent}: required npm dependency {slot} missing from production lock"
                        )
                continue
            if spec.startswith("npm:"):
                alias = re.fullmatch(r"npm:(@[^/@]+/[^@]+|[^@]+)(?:@.*)?", spec)
                if not alias or node_name(location, records[location]) != alias.group(1):
                    review.unresolved.setdefault(parent, set()).add(slot)
                    if locked:
                        review.errors.append(
                            f"{parent}: npm alias {slot} has inconsistent target {spec}"
                        )
                    continue
            review.depends("web", parent, refs[location])
            pending.append(location)
    return visited


def standalone_packages(standalone: Path, review: Review):
    modules = standalone / "node_modules"
    if not modules.is_dir() or not (standalone / "server.js").is_file():
        raise ValueError(f"incomplete Next standalone output at {standalone}")
    found = []
    for folder in [modules, *modules.rglob("node_modules")]:
        if not folder.is_dir():
            continue
        for entry in folder.iterdir():
            if entry.name.startswith(".") or not entry.is_dir():
                continue
            packages = entry.iterdir() if entry.name.startswith("@") else [entry]
            for package in packages:
                if not package.is_dir():
                    continue
                name = (
                    f"{entry.name}/{package.name}" if entry.name.startswith("@") else package.name
                )
                if is_sharp(name):
                    review.errors.append(f"standalone includes forbidden native package {name}")
                manifest = package / "package.json"
                if manifest.is_file():
                    data = json.loads(manifest.read_text("utf-8"))
                    if data.get("version"):
                        found.append((package.relative_to(standalone).as_posix(), name, data))
                    else:
                        review.errors.append(f"standalone package has no version: {name}")
                else:
                    review.errors.append(f"standalone package missing manifest: {name}")
    if not found:
        raise ValueError("empty standalone production dependency inventory")
    return found


def scan_web(root: Path, runtime: Path | None, review: Review) -> None:
    web = root / "web"
    lock = json.loads((web / "package-lock.json").read_text("utf-8"))["packages"]
    lock_base = lock[""]
    forbidden_root = [name for name in lock_base.get("dependencies", {}) if is_sharp(name)]
    if forbidden_root:
        review.errors.append(f"web directly depends on blocked native packages: {forbidden_root}")
    next_deps = lock.get("node_modules/next", {}).get("optionalDependencies", {})
    sharp_deps = lock.get("node_modules/sharp", {}).get("optionalDependencies", {})
    candidates = {}
    lock_refs = {"": "lucern-web"}
    for path, package in lock.items():
        if not path or package.get("dev"):
            continue
        name = node_name(path, package)
        if (
            package.get("optional")
            and "sharp" in next_deps
            and (name == "sharp" or (name in sharp_deps and is_sharp(name)))
        ):
            review.excluded.append(
                f"npm {name}@{package['version']} (Next optional standalone trace exclusion)"
            )
            continue
        expression, evidence = npm_license(name, package)
        component = Component(
            "npm",
            name,
            package["version"],
            expression,
            "production lock; " + evidence,
            hashes=npm_hashes(package),
        )
        lock_refs[path] = component.ref
        candidates[path] = component
    live = node_graph(lock, lock_refs, review, [""], locked=True)
    runtime_records = {}
    for path, component in candidates.items():
        if path not in live:
            review.excluded.append(
                f"{path} (no path from production lock root after trace exclusions)"
            )
            continue
        review.add("web", component)
        runtime_records[(component.name, component.version)] = lock[path]
    if not runtime_records:
        raise ValueError("empty production web lock")
    standalone = runtime / "web" if runtime else web / ".next/standalone"
    if standalone.is_dir() or runtime:
        standalone_records = {}
        standalone_refs = {}
        for path, name, actual in standalone_packages(standalone, review):
            name = actual.get("name") or name
            pkg = runtime_records.get((name, actual["version"]))
            evidence = dict(actual)
            if pkg and not actual.get("license"):
                evidence.update(integrity=pkg.get("integrity"), license=pkg.get("license"))
            expression, source = npm_license(name, evidence)
            component = Component("npm", name, actual["version"], expression, f"{path}; {source}")
            review.add("web", component)
            review.artifacts[component.ref] = path + "/package.json"
            standalone_records[path] = actual
            standalone_refs[path] = component.ref
        # Compiled chunks may provide imports without a package directory. The lock above
        # establishes those edges. Resolve physical ancestors for additional traced packages.
        additional = {
            path: ref
            for path, ref in standalone_refs.items()
            if (node_name(path, standalone_records[path]), standalone_records[path]["version"])
            not in runtime_records
        }
        node_graph(standalone_records, standalone_refs, review, additional, locked=False)
    else:
        review.excluded.append(
            "Standalone filesystem check awaits the target build; source inventory covers production lock inputs."
        )


def check_desktop(root: Path, review: Review) -> None:
    packages = json.loads((root / "apps/desktop/package-lock.json").read_text("utf-8"))["packages"]
    for path, data in packages.items():
        if not path or data.get("dev"):
            continue
        # The shell SBOM is emitted by emit-desktop-shell-sbom.mjs.
        name = node_name(path, data)
        expression, _ = npm_license(name, data)
        try:
            obligations = permitted(expression)
            if name in POLICY["denyPackage"]:
                raise ValueError("forbidden default dependency")
            if obligations and name.casefold() not in review.notices.casefold():
                raise ValueError("missing in THIRD_PARTY_NOTICES.md")
        except ValueError as exc:
            review.errors.append(f"desktop npm {name}@{data.get('version')}: {exc}")


def cyclone(layer: str, review: Review, version: str) -> dict:
    components = review.components[layer]
    reference = f"lucern-{layer}"
    records = []
    reachable = set()
    pending = [reference]
    while pending:
        current = pending.pop()
        if current not in reachable:
            reachable.add(current)
            pending.extend(review.edges[layer].get(current, ()))
    for ref, component in sorted(components.items()):
        record = component.cyclone()
        if ref not in reachable:
            if ref not in review.artifacts:
                review.errors.append(
                    f"{ref}: absent from dependency graph and no physical manifest evidence"
                )
            else:
                record["properties"].extend(
                    [
                        {"name": "lucern:relationship", "value": "inventory-only"},
                        {"name": "lucern:inventory-artifact", "value": review.artifacts[ref]},
                    ]
                )
        if missing := review.unresolved.get(ref):
            record["properties"].append(
                {"name": "lucern:unresolved-dependencies", "value": ", ".join(sorted(missing))}
            )
        records.append(record)
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {
            "component": {
                "type": "application",
                "name": f"Lucern {layer}",
                "version": version,
                "bom-ref": reference,
            },
            "properties": [
                {"name": "lucern:scan-mode", "value": "assembled" if review.release else "source"},
                {
                    "name": "lucern:inventory",
                    "value": (
                        "Installed target distributions"
                        if layer == "python" and review.release
                        else "Resolved requirements/full.txt"
                        if layer == "python"
                        else "Production lock build inputs plus available standalone package records"
                    ),
                },
            ],
        },
        "components": records,
        "dependencies": [
            {"ref": parent, "dependsOn": sorted(children)}
            for parent, children in sorted(review.edges[layer].items())
        ],
    }


def write_json(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check_open_core_profile(root: Path, review: Review) -> None:
    """Audit Open-Core curriculum pack isolation, license parity, SHA-256 sums, and AST firewall."""
    import ast as _ast

    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    from deeptutor.learning.atlas.pack_manifest import (
        load_pack_manifest,
        validate_manifest_license_consistency,
        validate_pack_xss_and_sanitization,
        verify_pack_sha256sums,
    )

    atlas_dir = root / "deeptutor" / "learning" / "atlas"
    intl_pack_dir = atlas_dir / "packs" / "intl-open-core-v1"
    if not intl_pack_dir.is_dir():
        review.errors.append(f"open-core profile missing pack directory: {intl_pack_dir}")
        return

    try:
        manifest = load_pack_manifest(intl_pack_dir)
    except Exception as exc:
        review.errors.append(f"open-core pack.manifest.json invalid: {exc}")
        return

    if manifest.distribution_tier != "open_core":
        review.errors.append(
            f"intl-open-core-v1 distribution_tier must be 'open_core', got {manifest.distribution_tier!r}"
        )
    if manifest.license_spdx not in POLICY["allow"]:
        review.errors.append(
            f"intl-open-core-v1 license_spdx {manifest.license_spdx!r} is not in allowlist"
        )

    sha_res = verify_pack_sha256sums(intl_pack_dir, manifest)
    if not sha_res.get("ok"):
        for err in sha_res.get("errors") or []:
            review.errors.append(f"open-core sha256: {err}")

    for err in validate_manifest_license_consistency(intl_pack_dir, manifest):
        review.errors.append(f"open-core license: {err}")

    for err in validate_pack_xss_and_sanitization(intl_pack_dir, manifest):
        review.errors.append(f"open-core sanitization: {err}")

    # AST firewall check on deeptutor/learning/atlas/**
    for py_file in sorted(atlas_dir.rglob("*.py")):
        if "__pycache__" in py_file.parts:
            continue
        tree = _ast.parse(py_file.read_text("utf-8"), filename=str(py_file))
        for node in _ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, _ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, _ast.ImportFrom) and node.module:
                mods = [node.module]
            for mod in mods:
                if mod.startswith(("deeptutor.agents", "deeptutor.config", "deeptutor.api", "fastapi", "electron")):
                    review.errors.append(
                        f"open-core AST boundary violation in {py_file.relative_to(root)}: {mod}"
                    )


def check_oem_profile(root: Path, review: Review) -> None:
    """Audit OEM / dual-license curriculum pack manifest structure."""
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

    from deeptutor.learning.atlas.pack_manifest import load_pack_manifest

    cn_pack_dir = root / "deeptutor" / "learning" / "atlas" / "packs" / "cn-stem-10-v2"
    if not cn_pack_dir.is_dir():
        review.errors.append(f"oem profile missing pack directory: {cn_pack_dir}")
        return
    try:
        manifest = load_pack_manifest(cn_pack_dir)
        if manifest.distribution_tier not in {"dual_license", "oem_reference"}:
            review.errors.append(
                f"cn-stem-10-v2 unexpected distribution_tier {manifest.distribution_tier!r}"
            )
    except Exception as exc:
        review.errors.append(f"oem pack.manifest.json invalid: {exc}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source-root", type=Path, default=ROOT, help="Released dt-src checkout or build snapshot"
    )
    parser.add_argument("--runtime", type=Path, help="Assembled desktop runtime before signing")
    parser.add_argument("--target", choices=["windows-x64", "macos-x64", "macos-arm64"])
    parser.add_argument("--release", action="store_true", help="Enforce release-gate checks")
    parser.add_argument(
        "--distribution-profile",
        choices=["all", "open-core", "oem"],
        default="all",
        help="Distribution profile audit scope (all, open-core, oem).",
    )
    parser.add_argument("--report", type=Path)
    parser.add_argument("--sbom-dir", type=Path)
    args = parser.parse_args(argv)
    if args.runtime and not args.target:
        parser.error("assembled verification requires --target")
    root = args.source_root.resolve()
    runtime = args.runtime.resolve() if args.runtime else None
    target = args.target or f"source-{platform.system().lower()}-{platform.machine().lower()}"
    review = Review(bool(runtime) or bool(args.release), "")
    if args.release and not runtime:
        review.errors.append("--release verification requires --runtime and --target")
    if not runtime:
        for blocker in (POLICY["u4Blocker"], POLICY["windowsCrtReview"]):
            if not args.target or blocker["target"] == target:
                review.deferred.append(
                    {key: blocker[key] for key in ("id", "target", "reason", "source", "resolution")}
                )
    try:
        legal_root = runtime / "core" if runtime else root
        review.notices = (legal_root / "THIRD_PARTY_NOTICES.md").read_text("utf-8")
        scan_python(root, runtime, target, review)
        scan_web(root, runtime, review)
        check_desktop(root, review)
        if args.distribution_profile in {"all", "open-core"}:
            check_open_core_profile(root, review)
        if args.distribution_profile in {"all", "oem"}:
            check_oem_profile(root, review)
        version = json.loads((root / "apps/desktop/package.json").read_text("utf-8"))["version"]
        for layer in ("python", "web"):
            sbom = cyclone(layer, review, version)
            if args.sbom_dir:
                write_json(args.sbom_dir / f"sbom-{layer}.cdx.json", sbom)
    except (OSError, ValueError, KeyError) as exc:
        review.errors.append(f"incomplete inventory: {exc}")
    result = {
        "mode": "assembled" if runtime else "source",
        "target": target,
        "distributionProfile": args.distribution_profile,
        "releaseApproved": bool(runtime and not review.errors),
        "counts": {layer: len(records) for layer, records in review.components.items()},
        "deferred": review.deferred,
        "nativeFindings": review.findings,
        "excluded": sorted(set(review.excluded)),
        "errors": sorted(set(review.errors)),
    }
    if args.report:
        write_json(args.report, result)
    for error in result["errors"]:
        print(f"ERROR {error}")
    for pending in review.deferred:
        print(
            f"DEFERRED {pending['id']} [{pending['target']}] {pending['reason']} {pending['resolution']}"
        )
    print(
        f"License scan ({result['mode']}/{target}): {result['counts']}, releaseApproved={result['releaseApproved']}, errors={len(result['errors'])}"
    )
    return int(bool(result["errors"]))


if __name__ == "__main__":
    sys.exit(main())
