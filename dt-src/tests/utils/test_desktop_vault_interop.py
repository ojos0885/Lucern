"""Exercise the actual Node controller, Python envelope publisher and on-disk format."""

import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import pytest


def test_desktop_helper_roundtrip_and_link_boundary(tmp_path, monkeypatch):
    node = shutil.which("node")
    if not node:
        pytest.skip("Desktop integration requires Node.js")
    root = Path(__file__).resolve().parents[2]
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    vault_path = tmp_path / "user" / "vault" / "kek.json"
    monkeypatch.setenv("DEEPTUTOR_HOME", str(workspace))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(workspace / "data"))
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(vault_path))
    script = """
import assert from 'node:assert/strict';
import { access, mkdir, readFile, symlink, writeFile } from 'node:fs/promises';
import path from 'node:path';
const [moduleURL, pythonPath, sourcePath, runtimeHome, file] = process.argv.slice(2);
const { DesktopVault, envelopeHelper } = await import(moduleURL);
const config = { pythonPath, sourcePath, runtimeHome };
function vault(at) {
  return new DesktopVault({file:at, helper:envelopeHelper(config,at), platform:'linux',
    safeStorage:{isEncryptionAvailable:()=>true,getSelectedStorageBackend:()=>'basic_text'}});
}
const first = vault(file);
assert.equal((await first.resolveDesktopVault()).status, 'unconfigured');
await assert.rejects(access(path.dirname(file)), {code:'ENOENT'});
const set = await first.addPassphraseSlot('portable sample phrase');
assert.equal(set.status, 'unlocked');
const next = vault(file);
assert.equal((await next.resolveDesktopVault()).status,'locked');
assert.equal((await next.unlockWithPassphrase('portable sample phrase')).kid, set.kid);
first.dispose(); next.dispose();

const physical = path.join(runtimeHome,'outside'), linked = path.join(runtimeHome,'redirect');
await mkdir(physical);
const marker = path.join(physical,'kek.json');
await writeFile(marker, '{"preserve":true}');
await symlink(physical, linked, process.platform === 'win32' ? 'junction' : 'dir');
const unsafe = vault(path.join(linked,'kek.json'));
assert.equal((await unsafe.resolveDesktopVault()).status,'locked');
await assert.rejects(unsafe.addPassphraseSlot('portable sample phrase'));
assert.equal(await readFile(marker,'utf8'), '{"preserve":true}');
"""
    result = subprocess.run(
        [
            node,
            "--input-type=module",
            "-",
            (root / "apps/desktop/src/vault-kek.mjs").as_uri(),
            sys.executable,
            str(root),
            str(workspace),
            str(vault_path),
        ],
        input=script,
        encoding="utf-8",
        capture_output=True,
        env=dict(os.environ),
        timeout=100,
    )
    assert result.returncode == 0, result.stderr
    envelope = json.loads(vault_path.read_text(encoding="utf-8"))
    slot = envelope["slots"]["passphrase"]
    derived = hashlib.scrypt(
        b"portable sample phrase",
        salt=base64.b64decode(slot["kdf"]["salt_b64"]),
        n=32768,
        r=8,
        p=1,
        dklen=32,
        maxmem=64 * 1024 * 1024,
    )
    key = AESGCM(derived).decrypt(
        base64.b64decode(slot["nonce_b64"]),
        base64.b64decode(slot["wrapped_kek_b64"]),
        ("lucern-kek-wrap:v1:" + envelope["kid"]).encode("ascii"),
    )
    assert len(key) == 32
    assert hashlib.sha256(b"lucern-kek-id:v1:" + key).hexdigest()[:8] == envelope["kid"]
