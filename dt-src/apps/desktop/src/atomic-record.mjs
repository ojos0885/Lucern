import { randomUUID } from 'node:crypto';
import { mkdir, open, rename, rm } from 'node:fs/promises';
import path from 'node:path';

// Only an exclusive open gives this attempt a temporary file it can discard.
// Recovery journals additionally sync the parent directory after publication.
export async function writeAtomicRecord(file, contents, check = () => {}) {
  const tmp = file + '.' + randomUUID() + '.tmp';
  const handle = await open(tmp, 'wx', 0o600);
  try {
    try {
      await handle.writeFile(contents);
      await handle.sync();
    } finally {
      await handle.close();
    }
    check();
    await rename(tmp, file);
  } catch (error) {
    await rm(tmp, { force: true }).catch(() => {});
    throw error;
  }
}

export async function writeAtomicJSON(file, data, check) {
  await mkdir(path.dirname(file), { recursive: true, mode: 0o700 });
  await writeAtomicRecord(file, JSON.stringify(data, null, 2), check);
}
