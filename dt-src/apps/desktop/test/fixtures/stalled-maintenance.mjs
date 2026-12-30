import { writeSync } from 'node:fs';
import { SourceRuntime } from '../../src/runtime.mjs';
import { RotatingLogWriter } from '../../src/rotating-log.mjs';

// Run the real supervisor on a dedicated IPC pipe. Never start a backend,
// send a network request or open an installed user's log.
let frame;
let aborts = 0;
const stopping = [];
process.on('message', message => {
  if (message.operation === 'vault-unlock') frame = message.payload;
});
const stall = signal => new Promise((resolve, reject) => {
  signal.addEventListener('abort', () => {
    aborts++;
    reject(signal.reason);
  }, { once: true });
  process.send({ type: 'stalled' });
});
SourceRuntime.prototype.start = async function () {
  this.state.phase = 'ready';
  this.settlement = { instance: 'test', port: 12345 };
  this.emit('backend-ready');
};
SourceRuntime.prototype.runtimeHealth = stall;
SourceRuntime.prototype.stop = async () => {
  stopping.push({ aborts, cleared: frame && !Object.hasOwn(frame, 'kek_b64') });
};
RotatingLogWriter.prototype.write = async () => {};
RotatingLogWriter.prototype.close = async () => {};
globalThis.fetch = (_, { signal }) => stall(signal);
process.on('exit', () => writeSync(1, JSON.stringify(stopping)));
await import('../../src/supervisor.mjs');
process.send({ type: 'listening' });
setTimeout(() => process.exit(2), 10_000).unref();
