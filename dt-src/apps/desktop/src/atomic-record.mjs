import { randomUUID } from 'node:crypto';
import { open, rename, rm } from 'node:fs/promises';

// Callers sync the parent directory after publication. Only a successful
// exclusive open gives this attempt a temporary file it can safely discard.
export async function writeAtomicRecord(file, contents) {
  const tmp = file + '.' + randomUUID() + '.tmp';
  const handle = await open(tmp, 'wx', 0o600);
  try {
    try {
      await handle.writeFile(contents);
      await handle.sync();
    } finally {
      await handle.close();
    }
    await rename(tmp, file);
  } catch (error) {
    await rm(tmp, { force: true }).catch(() => {});
    throw error;
  }
}
