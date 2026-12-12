"""Drive the desktop restore transaction using the real archive CLI and filesystem."""

from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest

from deeptutor.services.backup import engine


def test_desktop_restores_real_archive_and_rolls_back_on_windows_sharing_violation(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("Desktop integration requires Node")
    project = Path(__file__).resolve().parents[2]
    host_module = project / "apps/desktop/src/backup-host.mjs"
    home = tmp_path / "desktop home"
    root = home / "data"
    db = root / "user/chat_history.db"
    db.parent.mkdir(parents=True)
    with closing(sqlite3.connect(db)) as db_conn:
        db_conn.execute("CREATE TABLE messages(body TEXT)")
        db_conn.execute("INSERT INTO messages VALUES ('lesson before edit')")
        db_conn.commit()
    engine.cmd_export(SimpleNamespace(home=home, out=None, no_secrets=True, profile="full"))
    archive = next((home / "backups").glob("*.zip"))

    def read_note():
        with closing(sqlite3.connect(db)) as db_conn:
            return db_conn.execute("SELECT body FROM messages").fetchone()[0]

    with closing(sqlite3.connect(db)) as db_conn:
        db_conn.execute("UPDATE messages SET body='later lesson'")
        db_conn.commit()
    program = tmp_path / "restore.mjs"
    program.write_text(
        """
import {pathToFileURL} from 'node:url';
import path from 'node:path';
const [source, home, zip, python, project] = process.argv.slice(2);
const {createBackupHost} = await import(pathToFileURL(source));
let detached = false, started = false;
const native = createBackupHost({
  home, profileDir: path.join(home, 'desktop-profile'),
  config: () => ({pythonPath:python, sourcePath:project}), getWindow:()=>undefined,
  dialog: {showOpenDialog:async()=>({filePaths:[zip]}), showMessageBox:async()=>({response:1})},
  rpc: async (op, body) => {
    if (op === 'authorize' && body.ticket === 'native-fixture') return {};
    if (op === 'health-summary' && started) return {ok:true,databases:1};
    if (op === 'rebuild-fts') return {};
    throw new Error('Unexpected maintenance operation ' + op);
  },
  async detach() {detached = true;},
  async stop() {if(!detached) throw new Error('View is still attached'); started=false;},
  async start() {started=true;},
  async attach() {if(!started) throw new Error('Service is offline'); detached=false;},
});
try {
  console.log(JSON.stringify(await native.perform('restore','native-fixture')));
} catch (error) {
  if (!started || detached) throw new Error('Original host did not restart', {cause:error});
  console.log(JSON.stringify({failed:true,code:error.code}));
}
""",
        encoding="utf-8",
    )
    args = [
        node,
        str(program),
        str(host_module),
        str(home),
        str(archive),
        sys.executable,
        str(project),
    ]

    def run_host():
        result = subprocess.run(
            args, cwd=tmp_path, check=True, capture_output=True, text=True, timeout=60
        )
        return json.loads(result.stdout)

    if os.name == "nt":
        # Windows denies renaming the parent while this file handle lacks FILE_SHARE_DELETE.
        with db.open("rb"):
            failure = run_host()
            assert failure["failed"] and failure["code"] in {"EPERM", "EBUSY", "EACCES"}
        assert read_note() == "later lesson"
        assert not (home / "desktop-profile/restore-transaction.json").exists()
    assert run_host()["restored"]
    assert read_note() == "lesson before edit"
    rollback = next(home.glob("data.restore-previous-*"))
    with closing(sqlite3.connect(rollback / "user/chat_history.db")) as db_conn:
        assert db_conn.execute("SELECT body FROM messages").fetchone()[0] == "later lesson"
