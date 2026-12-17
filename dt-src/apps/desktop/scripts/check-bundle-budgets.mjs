import { readdir, stat } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const MIB = 1024 * 1024;

/**
 * Hard CI ceilings for packaged desktop deliverables (ADR-A2 / v1.3.2 anti-regression gate).
 * Baseline v1.3.1 actuals: Setup.exe 412.7 MiB, Portable.zip 415.9 MiB, Store.msix 401.7 MiB.
 * Ceilings intentionally prevent accidental bundling of TeXLive / FFmpeg / PyTorch / unpruned locales.
 */
export const BUNDLE_BUDGETS_MIB = Object.freeze({
  windowsSetup: 480,
  windowsPortable: 480,
  windowsMsix: 460,
  macosDmg: 520,
  runtimeArchive: 340,
});

function classifyArtifact(name) {
  if (name.endsWith('-Setup.exe')) return ['windowsSetup', BUNDLE_BUDGETS_MIB.windowsSetup];
  if (name.endsWith('-Portable.zip')) return ['windowsPortable', BUNDLE_BUDGETS_MIB.windowsPortable];
  if (name.endsWith('-Store.msix')) return ['windowsMsix', BUNDLE_BUDGETS_MIB.windowsMsix];
  if (name.endsWith('.dmg')) return ['macosDmg', BUNDLE_BUDGETS_MIB.macosDmg];
  if (name.startsWith('open-deeptutor-core-') && name.endsWith('.tar.gz')) {
    return ['runtimeArchive', BUNDLE_BUDGETS_MIB.runtimeArchive];
  }
  return null;
}

export async function checkBundleBudgets(outDir, customBudgets = BUNDLE_BUDGETS_MIB) {
  const entries = await readdir(outDir, { withFileTypes: true });
  const checked = [];
  const failures = [];

  for (const entry of entries) {
    if (!entry.isFile()) continue;
    const match = classifyArtifact(entry.name);
    if (!match) continue;
    const [kind, defaultMaxMib] = match;
    const maxMib = Number(customBudgets[kind] ?? defaultMaxMib);
    const fullPath = path.join(outDir, entry.name);
    const info = await stat(fullPath);
    const sizeMib = Number((info.size / MIB).toFixed(2));
    const passed = info.size > 0 && sizeMib <= maxMib;
    const row = { name: entry.name, kind, sizeMib, maxMib, passed };
    checked.push(row);
    if (!passed) {
      failures.push(
        `${entry.name} (${sizeMib} MiB) exceeds ${kind} budget (${maxMib} MiB)`,
      );
    }
  }

  return {
    outDir: path.resolve(outDir),
    checked,
    failures,
    passed: checked.length > 0 && failures.length === 0,
  };
}

if (process.argv[1] && pathToFileURL(path.resolve(process.argv[1])).href === import.meta.url) {
  const targetDir = process.argv[2] || path.resolve('out');
  const report = await checkBundleBudgets(targetDir);
  console.log(JSON.stringify(report, null, 2));
  if (!report.passed) {
    if (report.checked.length === 0) {
      console.error(`No packaged desktop artifacts found in ${report.outDir}`);
    } else {
      for (const line of report.failures) console.error(`FAIL: ${line}`);
    }
    process.exitCode = 1;
  }
}
