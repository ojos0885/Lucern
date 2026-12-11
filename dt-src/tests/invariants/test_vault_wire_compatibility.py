"""Verify the persisted credential and passphrase formats with Node's independent crypto API."""

import base64
import json
import os
import shutil
import subprocess

import pytest

from deeptutor.utils.secrets_vault import SecretsVault

NODE_PROBE = """
const { createDecipheriv, createCipheriv, createHash, randomBytes, scryptSync } = require('node:crypto');
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const { kid, slots } = input.envelope;
const slot = slots.passphrase;
const b64 = value => Buffer.from(value, 'base64');
const wrappingKey = scryptSync(input.phrase, b64(slot.kdf.salt_b64), 32,
  { N: 32768, r: 8, p: 1, maxmem: 64 * 1024 * 1024 });
function decrypt(key, nonce, aad, body) {
  const cipher = createDecipheriv('aes-256-gcm', key, nonce);
  cipher.setAAD(Buffer.from(aad));
  cipher.setAuthTag(body.subarray(-16));
  return Buffer.concat([cipher.update(body.subarray(0, -16)), cipher.final()]);
}
const key = decrypt(wrappingKey, b64(slot.nonce_b64), 'lucern-kek-wrap:v1:' + kid,
  b64(slot.wrapped_kek_b64));
const keyId = createHash('sha256').update('lucern-kek-id:v1:').update(key).digest('hex').slice(0, 8);
const prefix = 'lucern-vault:v1:' + keyId + ':';
if (kid !== keyId || !input.sealed.startsWith(prefix)) throw Error('key identifier mismatch');
const body = Buffer.from(input.sealed.slice(prefix.length), 'base64url');
const aad = prefix + 'model_catalog';
const read = decrypt(key, body.subarray(0, 12), aad, body.subarray(12));
const nonce = randomBytes(12);
const cipher = createCipheriv('aes-256-gcm', key, nonce);
cipher.setAAD(Buffer.from(aad));
const encoded = Buffer.concat([nonce, cipher.update(input.reply, 'utf8'), cipher.final(),
  cipher.getAuthTag()]).toString('base64url');
process.stdout.write(JSON.stringify({ matched: read.toString('utf8') === input.sample,
  sealed: prefix + encoded }));
"""


def test_passphrase_slot_and_unicode_fields_round_trip_between_python_and_node(
    isolated_vault_paths, monkeypatch
):
    node = shutil.which("node")
    if not node:
        pytest.skip("The cross-runtime check requires a local Node executable")
    monkeypatch.setenv("LUCERN_VAULT_KEY", base64.b64encode(os.urandom(32)).decode("ascii"))
    vault = SecretsVault(isolated_vault_paths)
    phrase = "临时互操作样本 é"
    sample, reply = "first 样本 🪶", "second 样本 e\u0301"
    sealed = vault.seal(sample, aad_scope="model_catalog")
    vault.add_passphrase_slot(phrase)
    probe = {
        "envelope": json.loads(isolated_vault_paths.read_text(encoding="utf-8")),
        "phrase": phrase,
        "sample": sample,
        "reply": reply,
        "sealed": sealed,
    }
    child = subprocess.run(
        [node, "-e", NODE_PROBE], input=json.dumps(probe).encode(), capture_output=True,
        check=True, timeout=15,
    )
    result = json.loads(child.stdout)
    assert result["matched"]
    assert vault.unseal(result["sealed"], aad_scope="model_catalog") == reply
