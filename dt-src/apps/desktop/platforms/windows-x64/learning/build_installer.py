"""Build the per-user Windows x64 installer from a sealed, pre-expanded desktop kit."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
import zipfile

HERE = Path(__file__).resolve().parent

def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()

def build(kit, output, version, scratch):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,48}", version):
        raise ValueError("Invalid release version")
    app = kit / "resources/app"
    runtime = kit / "resources/runtime"
    manifest = kit / "resources/learning-edition.json"
    node = runtime / "node/node.exe"
    for file in [manifest, node, runtime / "python/python.exe", runtime / "web/server.js", kit / "Open DeepTutor.exe"]:
        if not file.is_file():
            raise ValueError("Incomplete staged kit: " + str(file))
    for name in ["workspace", ".git", ".env", "resources/seed", "resources/runtime/core/data"]:
        if (kit / name).exists():
            raise ValueError("Unexpected private or duplicate runtime directory: " + name)
    verify = "import{readFileSync as r}from'node:fs';import{verifyManifest as v}from'./src/bundles.mjs';v(JSON.parse(r(process.argv[1])),r('assets/runtime-public.pem'),'x64','win32');"
    subprocess.run([node, "--input-type=module", "-e", verify, manifest], cwd=app, check=True)
    output.mkdir(parents=True, exist_ok=True)
    exe = output / ("DeepTutor-Learning-" + version + "-Windows-x64-Setup.exe")
    if output.resolve().is_relative_to(kit) or scratch.resolve().is_relative_to(kit):
        raise ValueError("Build output and temporary files must be outside the input")
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    args = [compiler, "/nologo", "/codepage:65001", "/utf8output", "/target:winexe", "/platform:x64", "/optimize+",
            "/win32icon:" + str(app / "assets/icon.ico"), "/win32manifest:" + str(HERE / "app.manifest"),
            "/r:System.dll", "/r:System.Core.dll", "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", "/r:System.IO.Compression.dll",
            "/r:Microsoft.CSharp.dll"]
    scratch.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=scratch, prefix="deeptutor-setup-") as tmp:
        work = Path(tmp)
        manager = work / "DeepTutor.exe"
        subprocess.run([*args, "/out:" + str(manager), HERE/"InstallEngine.cs", HERE/"Manager.cs"], check=True)
        payload = work/"payload.zip"
        size = count = 0
        with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
            for path in sorted(kit.rglob("*")):
                if path.is_symlink() or path.is_junction():
                    raise ValueError("Package inputs cannot escape the kit: " + str(path))
                if not path.is_file():
                    continue
                rel = path.relative_to(kit)
                if "__pycache__" in rel.parts or path.suffix == ".pyc":
                    continue
                if any(x in {".git", ".env", "user-secrets"} for x in rel.parts):
                    raise ValueError("Private path: " + str(rel))
                archive.write(path, rel.as_posix())
                size += path.stat().st_size
                count += 1
        stamp = work/"Build.g.cs"
        stamp.write_text('namespace DeepTutorSetup {internal static class Build {public const string Version="' + version +
                         '"; public const string Sha="' + digest(payload) + '"; public const long Size=' + str(size) + 'L;}}', encoding="ascii")
        staged_exe = work/"Setup.exe"
        subprocess.run([*args, "/out:" + str(staged_exe), "/resource:"+str(payload)+",DeepTutor.Payload",
                        "/resource:"+str(manager)+",DeepTutor.Manager", HERE/"InstallEngine.cs", HERE/"Setup.cs", stamp],check=True)
        # Commit only a complete installer, also when the deliverable is on another drive.
        import shutil
        import uuid
        pending = output / (".setup-" + uuid.uuid4().hex + ".tmp")
        try:
            shutil.copyfile(staged_exe, pending)
            os.replace(pending, exe)
        finally:
            pending.unlink(missing_ok=True)
    return {"file":str(exe), "sha256":digest(exe), "bytes":exe.stat().st_size, "unpacked_bytes":size, "files":count}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("kit","output","scratch"):
        parser.add_argument("--"+option,type=Path,required=True)
    parser.add_argument("--version",required=True)
    a=parser.parse_args()
    print(json.dumps(build(a.kit.resolve(),a.output.resolve(),a.version,a.scratch.resolve()),ensure_ascii=False,indent=2))

