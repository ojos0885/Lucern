import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { rm } from 'node:fs/promises';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';
import { translate } from './i18n.mjs';
import { BackupOrchestrator } from './backup-orchestrator.mjs';
import { buildIsolatedPythonEnv } from './python-env.mjs';
import { targetKey } from './upgrade-rollback.mjs';
import { discardResponse } from './response-cleanup.mjs';

const execute = promisify(execFile);
const operations = new Set([
  'quiesce',
  'shutdown',
  'authorize',
  'health-summary',
  'rebuild-fts',
  'vault-unlock',
  'power-event',
  'host-metrics',
  'memory-pressure',
]);

export async function maintenanceRequest(connection, operation, payload = {}, signal) {
  if (
    !operations.has(operation) ||
    !connection?.instance ||
    !Number.isInteger(connection.port) ||
    connection.port < 1 ||
    connection.port > 65535
  )
    throw new Error('Local maintenance service is unavailable.');
  const base = 'http://127.0.0.1:' + connection.port;
  const response = await fetch(base + '/internal/maintenance/' + operation, {
    method: 'POST',
    redirect: 'error',
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(20000)]) : AbortSignal.timeout(20000),
    headers: { 'Content-Type': 'application/json', 'X-DeepTutor-Instance': connection.instance },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    void discardResponse(response);
    throw new Error('Maintenance request failed (' + response.status + '): ' + operation);
  }
  const raw = await response.text();
  return raw ? JSON.parse(raw) : {};
}

export function supervisorRequest(child, operation, payload = {}, signal, recoveryGeneration) {
  if (signal?.aborted) return Promise.reject(signal.reason);
  if (!child?.connected || (!operations.has(operation) && !['runtime-health', 'log-tail'].includes(operation)))
    return Promise.reject(new Error('Desktop service is offline.'));
  return new Promise((resolve, reject) => {
    const id = randomUUID();
    let settled = false;
    const finish = (fn, value, cancelRemote = false) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      signal?.removeEventListener('abort', cancel);
      child.removeListener('exit', gone);
      child.removeListener('disconnect', gone);
      child.removeListener('message', received);
      fn(value);
      // Detach first. A reply or a closing IPC pipe must not replace the
      // timeout/abort reason or leave listeners on the next supervisor.
      if (cancelRemote && child.connected) {
        try { child.send({ type: 'cancel-maintenance', id }, () => {}); } catch {}
      }
    };
    const cancel = () => finish(reject, signal.reason, true);
    const gone = () => finish(reject, new Error('Desktop service stopped.'));
    const received = (message) => {
      if (message?.type === 'maintenance-result' && message.id === id) {
        if (message.error) finish(reject, new Error(message.error));
        else finish(resolve, message.value);
      }
    };
    const timer = setTimeout(() => finish(reject, new Error('Maintenance request timed out.'), true), 22000);
    signal?.addEventListener('abort', cancel, { once: true });
    child.on('message', received);
    child.once('exit', gone);
    child.once('disconnect', gone);
    const message = { type: 'maintenance', id, operation, payload };
    if (recoveryGeneration !== undefined) message.recoveryGeneration = recoveryGeneration;
    try {
      child.send(message, (error) => {
        if (error) finish(reject, error);
      });
    } catch (error) {
      finish(reject, error);
    }
  });
}

export function credentialRefillLabels(fields, language) {
  const groups = new Set();
  for (const field of fields) {
    const file = field.split('#', 1)[0].split('/').at(-1).toLowerCase();
    let group = 'refillOther';
    if (/^(?:model_catalog|settings_draft)\.json/.test(file)) group = 'refillModel';
    else if (/^due_reminders\.json/.test(file)) group = 'refillReminder';
    else if (/webdav/.test(file)) group = 'refillWebdav';
    else if (/^(?:document_parsing|mineru)\.json/.test(file)) group = 'refillParser';
    else if (/^llamaindex\.json/.test(file)) group = 'refillReranker';
    else if (/^(?:kb_config|ima|lightrag_server)\.json/.test(file)) group = 'refillKnowledge';
    else if (/^(?:auth|users\.json|device_credentials|clipper_tokens|lan_companion_devices)/.test(file)) group = 'refillLogin';
    else if (/^(?:integrations|skill_hub_auth)\.json/.test(file)) group = 'refillIntegrations';
    groups.add(translate(language, group));
  }
  return [...groups];
}

export function privateImpactLabels(summary, language) {
  const zh = language?.startsWith('zh');
  const impact = summary.private_impact ?? {};
  const labels = (fields) => credentialRefillLabels(fields ?? [], language).join(zh ? '、' : ', ');
  const redacted = labels(impact.redacted);
  const bound = labels(impact.machine_bound);
  const refill = labels(summary.refill_fields);
  return [
    redacted && (zh ? '已脱敏 · ' : 'Redacted · ') + redacted,
    bound && (zh ? '机器绑定 · ' : 'Machine-bound · ') + bound,
    refill && (zh ? '需要重新输入 · ' : 'Re-enter · ') + refill,
    zh ? '未纳入备份 · 本机用户凭据库、MCP 连接及密钥库主密钥' :
      'Excluded · local user credentials, MCP connections and the vault master key',
    impact.local_stores?.length && (impact.can_preserve
      ? (zh ? '已验证本机账户和密钥库。可选择保留本机凭据库和 MCP 连接。' :
        'Local account and vault verified. You can retain the local credential and MCP stores.')
      : (zh ? '本机私有配置将单独隔离。请在恢复后检查密钥库并重新配置连接。' :
        'Local private stores will stay isolated. Check the vault and reconnect services after restore.')),
  ].filter(Boolean);
}

export function createBackupHost(options) {
  const { home, profileDir, dialog, getWindow, rpc, language } = options;
  const copy = (en, zh) => (language?.() === 'zh' ? zh : en);
  let verifiedKid;
  async function unlockedKid() {
    const status = options.vaultStatus?.();
    return status?.status === 'unlocked' && /^[a-f0-9]{8}$/.test(status.kid) ? status.kid : null;
  }
  async function engine(...args) {
    const { pythonPath, sourcePath } = options.config();
    return (
      await execute(pythonPath, ['-X', 'utf8', '-m', 'deeptutor.services.backup', '--home', home, ...args], {
        cwd: sourcePath,
        windowsHide: true,
        timeout: 600000,
        maxBuffer: 4 * 1024 * 1024,
        env: buildIsolatedPythonEnv(
          Object.fromEntries(
            Object.entries(process.env).filter(([name]) =>
              /^(PATH|PATHEXT|SYSTEMROOT|WINDIR|TEMP|TMP|TMPDIR|USERPROFILE|HOME|LANG|LC_ALL|TZ|APPDATA|LOCALAPPDATA)$/i.test(
                name
              )
            )
          ),
          {
            DEEPTUTOR_HOME: home,
            PYTHONPATH: sourcePath,
          },
        ),
      })
    ).stdout;
  }
  const host = {
    ...options,
    dataDir: path.join(home, 'data'),
    profileDir,
    async chooseArchive() {
      const pick = await dialog.showOpenDialog(getWindow(), {
        properties: ['openFile'],
        filters: [{ name: 'Lucern ZIP', extensions: ['zip'] }],
      });
      return pick.canceled ? null : pick.filePaths[0];
    },
    async prepare(file, stage) {
      // A locked or damaged local vault cannot prevent recovery of learning data.
      // The CLI can still compare a readable public kid, or report the fields to refill.
      let kid;
      try { kid = await options.vaultKid?.(); } catch { kid = null; }
      if (kid != null && !/^[a-f0-9]{8}$/.test(kid)) throw new Error('Invalid vault identifier.');
      verifiedKid = await unlockedKid();
      return JSON.parse(await engine('prepare-restore', file, '--stage', stage, ...(kid ? ['--vault-kid', kid] : []),
        ...(kid && verifiedKid === kid ? ['--vault-unlocked'] : [])));
    },
    async checkBinding() {
      if (!verifiedKid || await unlockedKid() !== verifiedKid || await options.vaultKid?.() !== verifiedKid) {
        throw new Error('Local vault changed during restore.');
      }
    },
    async confirm(summary) {
      const detail = [
        copy('Files: ', '文件数：') + summary.files,
        copy('Bytes: ', '字节数：') + summary.total_bytes,
        summary.profile,
        summary.external_attachments && copy(
          'Files in the external attachment folder are excluded. Transfer them separately.',
          '备份未包含独立附件目录，请单独迁移其中的文件。',
        ),
        summary.unclaimed_family_profiles?.length && copy(
          'Unclaimed family profile IDs (no automatic matching) ',
          '以下家庭档案 ID 待认领，不会按姓名自动匹配 ',
        ) + summary.unclaimed_family_profiles.join(', '),
        ...privateImpactLabels(summary, language?.()),
      ]
        .filter(Boolean)
        .join('\n');
      const choice = await dialog.showMessageBox(getWindow(), {
        type: 'warning',
        message: copy('Restore this archive?', '恢复此备份？'),
        detail,
        buttons: [
          copy('Cancel', '取消'), copy('Restore and isolate local stores', '恢复并隔离本机配置'),
          ...(summary.private_impact?.can_preserve ? [copy('Restore and retain local stores', '恢复并保留本机配置')] : []),
        ],
        defaultId: 0,
        cancelId: 0,
      });
      if (choice.response === 2 && summary.private_impact?.can_preserve) return 'preserve';
      return choice.response === 1;
    },
    async checkHealth(signal = AbortSignal.timeout(30000), expected = 0) {
      for (;;) {
        signal.throwIfAborted();
        try {
          const health = await rpc('health-summary', { expected_databases: expected }, signal);
          if (health.ok || (expected > 0 && health.databases < expected)) return health;
        } catch (error) {
          if (signal.aborted) throw error;
        }
        await delay(200, undefined, { signal });
      }
    },
    scheduleIndexRebuild: () => rpc('rebuild-fts'),
    async showCredentialNotice(fields) {
      await dialog.showMessageBox(getWindow(), {
        type: 'info',
        message: copy('Re-enter the following credentials in Settings.', '请在设置中重新输入以下凭据。'),
        detail: credentialRefillLabels(fields, language?.()).join('\n'),
      });
    },
  };
  const restore = new BackupOrchestrator(host);
  return {
    recover: () => restore.recover(),
    async perform(action, ticket, profile = 'full') {
      if (!['restore', 'export'].includes(action) || typeof ticket !== 'string' || ticket.length > 128)
        throw new Error('Invalid desktop backup operation.');
      await rpc('authorize', { ticket, action });
      if (action === 'restore') return restore.restore();
      if (!['full', 'compact-learning'].includes(profile)) throw new Error('Unknown backup profile.');
      const result = await rpc('quiesce', { profile, max_hold_ms: 15000 });
      const stage = path.resolve(home, '.backup-stage', result.snapshot_epoch_id);
      if (!/^[0-9a-f]{32}$/.test(result.snapshot_epoch_id)
          || typeof result.stage_dir !== 'string'
          || targetKey(result.stage_dir) !== targetKey(stage))
        throw new Error('Unexpected capture location.');
      try {
        const kid = await unlockedKid();
        await engine('export', '--no-secrets', '--profile', profile, '--snapshot', stage,
          ...(kid ? ['--vault-kid', kid] : []));
        return { created: true };
      } finally {
        await rm(stage, { recursive: true, force: true });
      }
    },
  };
}
