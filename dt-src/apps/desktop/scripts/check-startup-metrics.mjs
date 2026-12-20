import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const budgets = { splash_ms: 400, backend_ms: 2500, total_ms: 4000 };

export function measureStartup(rows, minimum = 20) {
  const result = {};
  for (const host of ['bundled', 'attached']) {
    const samples = rows.filter((row) => row.host === host);
    if (samples.length < minimum) throw new Error(host + ' requires ' + minimum + ' cold starts.');
    const processObserved = samples.some((row) => 'observed' in row || 'process_to_usable_ms' in row);
    const fields = ['splash_ms', 'backend_ms', 'paint_ms', 'total_ms'];
    if (processObserved) fields.push('process_to_usable_ms');
    const shortcutObserved = samples.some((row) => 'shell_dispatch_to_usable_ms' in row);
    if (shortcutObserved) fields.push('shell_dispatch_ms', 'shell_dispatch_to_usable_ms');
    const valid = processObserved ? samples.filter((row) =>
      row.observed === true && row.graceful_exit === true && row.action?.focused === true &&
      (host !== 'bundled' || row.backend_clean_exit === true) &&
      row.action?.hydrated === true && row.private_desktop_verified === true && row.owned_processes_after_quit === 0
    ) : samples;
    const p95 = {};
    for (const field of fields) {
      const values = samples.map((row) => row[field]);
      if (processObserved && values.some((value) => !Number.isFinite(value) || value < 0)) {
        p95[field] = null;
        continue;
      }
      if (values.some((value) => !Number.isFinite(value) || value < 0))
        throw new Error('Invalid timing for ' + host);
      values.sort((a, b) => a - b);
      p95[field] = values[Math.ceil(values.length * 0.95) - 1];
    }
    result[host] = {
      count: samples.length,
      p95,
      clock: processObserved ? 'process-and-electron-ready' : 'electron-ready',
      ...(processObserved ? { independently_verified: valid.length } : {}),
      ...(shortcutObserved ? { shell_dispatch_within_4s: Number.isFinite(p95.shell_dispatch_to_usable_ms) &&
        p95.shell_dispatch_to_usable_ms <= budgets.total_ms } : {}),
      passed: valid.length === samples.length && Object.values(p95).every(Number.isFinite) &&
        Object.entries(budgets).every(([key, limit]) => Number.isFinite(p95[key]) && p95[key] <= limit) &&
        (!processObserved || (Number.isFinite(p95.process_to_usable_ms) && p95.process_to_usable_ms <= budgets.total_ms)),
    };
  }
  return result;
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  const rows = [];
  for (const file of process.argv.slice(2)) {
    rows.push(
      ...(await readFile(file, 'utf8'))
        .split(/\r?\n/)
        .filter(Boolean)
        .map((line) => JSON.parse(line))
    );
  }
  const result = measureStartup(rows);
  console.log(JSON.stringify(result, null, 2));
  if (Object.values(result).some((host) => !host.passed)) process.exitCode = 1;
}
