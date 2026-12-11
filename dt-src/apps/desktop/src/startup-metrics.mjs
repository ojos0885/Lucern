import { appendFile, mkdir, readFile, rename, stat, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { performance } from 'node:perf_hooks';

const MAX_METRICS_BYTES = 1024 * 1024;
const KEEP_METRICS_LINES = 500;

async function trimStartupMetrics(logPath) {
  const info = await stat(logPath).catch(() => null);
  if (!info || info.size < MAX_METRICS_BYTES) return;
  const raw = await readFile(logPath, 'utf8').catch(() => '');
  const lines = raw.split(/\r?\n/).filter(Boolean).slice(-KEEP_METRICS_LINES);
  const tmp = `${logPath}.tmp`;
  await writeFile(tmp, lines.join('\n') + (lines.length ? '\n' : ''), { mode: 0o600 });
  await rename(tmp, logPath);
}

export function startupMetrics(home, host, clock = () => performance.now()) {
  const stamps = {};
  return async function mark(phase, source) {
    if (stamps[phase] !== undefined) return;
    stamps[phase] = clock();
    if (phase === 'splash') {
      stamps.splashTimestamp = new Date().toISOString();
      stamps.splashSource = source;
    }
    if (
      stamps.ready === undefined ||
      stamps.splash === undefined ||
      stamps.backend === undefined ||
      stamps.paint === undefined ||
      stamps.done
    )
      return;
    stamps.done = true;
    const log = path.join(home, 'data', 'user', 'logs', 'startup-metrics.jsonl');
    const ms = (start, end) => Math.max(0, Math.round(stamps[end] - stamps[start]));
    const row = {
      timestamp: new Date().toISOString(),
      host,
      first_frame_timestamp: stamps.splashTimestamp,
      ...(stamps.splashSource ? { splash_source: stamps.splashSource } : {}),
      splash_ms: ms('ready', 'splash'),
      backend_ms: ms('splash', 'backend'),
      paint_ms: ms('backend', 'paint'),
      total_ms: ms('ready', 'paint'),
    };
    await mkdir(path.dirname(log), { recursive: true, mode: 0o700 });
    await appendFile(log, JSON.stringify(row) + '\n', { mode: 0o600 });
    await trimStartupMetrics(log).catch(() => {});
  };
}
