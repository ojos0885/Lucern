#!/usr/bin/env python3
"""Export a complete source handoff, including local uncommitted source files.

Does not include credentials, learning data, virtualenvs, caches or dependencies.
Network access is required to install dependencies using the supplied metadata.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_DIRS = {'.git', '.venv', 'venv', 'node_modules', '__pycache__',
                 '.pytest_cache', '.vitest-tmp', 'dist', 'build', '.next', 'out'}
SOURCE_DIRS = {'deeptutor', 'deeptutor_cli', 'deeptutor_web', 'web', 'tests', 'scripts',
               'tools', 'requirements', 'packaging', 'docs', 'docs-for-user', 'examples', 'assets', '.github'}


def source_files(root: Path) -> list[Path]:
    proc = subprocess.run(['git', '-C', str(root), 'ls-files', '-z', '--cached', '--others', '--exclude-standard'],
                          check=True, capture_output=True)
    files = []
    for name in sorted(set(proc.stdout.decode('utf-8').split('\0')) - {''}):
        relative = Path(name)
        if relative.is_absolute() or '..' in relative.parts:
            raise ValueError(f'Unsafe source path: {name}')
        if relative.parts[0] == 'data':
            continue
        if any(p in EXCLUDED_DIRS or p.startswith('.next-') for p in relative.parts[:-1]):
            continue
        if len(relative.parts) > 1 and relative.parts[0] not in SOURCE_DIRS:
            continue
        if relative.name.startswith('.env') and relative.name != '.env.example':
            continue
        if relative.suffix.lower() in {'.pyc', '.log'}:
            continue
        path = root / relative
        if not path.is_file():  # tracked deletions are intentionally absent
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f'Source symlink is not supported: {name}')
        files.append(relative)
    return files


def build_archive(root: Path, destination: Path) -> dict:
    files = source_files(root)
    required = {'pyproject.toml', 'web/package-lock.json', 'tools/dt-backup.py',
                'tools/dt-accept.py', 'tools/dt-accept-cases.json'}
    if not required.issubset({p.as_posix() for p in files}):
        raise ValueError('Source tree lacks required handoff files')
    if destination.resolve().is_relative_to(root.resolve()):
        raise ValueError('Write the handoff outside the source tree')
    head = subprocess.run(['git','-C',str(root),'rev-parse','HEAD'], check=True,
                          capture_output=True,text=True).stdout.strip()
    destination.parent.mkdir(parents=True, exist_ok=True)
    manifest = []
    # Exclusive create avoids silently replacing a previously frozen delivery.
    with zipfile.ZipFile(destination, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for relative in files:
            content = (root / relative).read_bytes()
            manifest.append({'path': relative.as_posix(), 'bytes': len(content),
                             'sha256': hashlib.sha256(content).hexdigest()})
            z.writestr('source/' + relative.as_posix(), content)
        metadata = {'schema': 1, 'git_head': head, 'includes_working_tree_changes': True,
                    'installation': 'See source/tools/README.md; dependencies are not vendored.',
                    'files': manifest}
        z.writestr('MANIFEST.json', json.dumps(metadata, ensure_ascii=False, indent=2))
    with zipfile.ZipFile(destination) as z:
        if z.testzip() is not None:
            raise RuntimeError('Archive CRC verification failed')
        for entry in manifest:
            digest = hashlib.sha256(z.read('source/' + entry['path'])).hexdigest()
            if digest != entry['sha256']:
                raise RuntimeError('Archive content changed: ' + entry['path'])
    return {'archive': str(destination), 'source_files': len(files), 'bytes': destination.stat().st_size,
            'sha256': hashlib.sha256(destination.read_bytes()).hexdigest(), 'git_head': head}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build_archive(ROOT, args.out), ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
