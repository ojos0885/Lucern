import { maintenanceRequest } from './backup-host.mjs';
import { redactText, registerLogSecret } from './log-redactor.mjs';
import { RotatingLogWriter } from './rotating-log.mjs';
import { SourceRuntime } from './runtime.mjs';

let runtime;
let log;
let stopping = false;
const requests = new Map();
function send(value) { if (process.connected) process.send(value); }

async function stop() {
  if (stopping) return;
  stopping = true;
  try {
    for (const cancel of requests.values()) cancel();
    requests.clear();
    await runtime?.stop();
    await log?.close();
    if (process.connected) await new Promise(resolve => process.send({ type: 'services-stopped' }, resolve));
    process.exit(0);
  } catch { process.exit(1); }
}

process.on('message', async message => {
  if (message.type === 'cancel-maintenance') return requests.get(message.id)?.();
  if (message.type === 'maintenance' && !stopping) {
    if (message.operation === 'log-tail') {
      const value = log?.degraded ? '[Runtime logging paused. Redacted memory tail follows.]\n' + log.tail.toString() : null;
      send({ type: 'maintenance-result', id: message.id, value });
      return;
    }
    const controller = new AbortController();
    const clearUnlock = () => {
      if (message.operation === 'vault-unlock' && message.payload) delete message.payload.kek_b64;
    };
    // The runtime can take seconds to drain. Drop the incoming key frame
    // immediately, even if a stalled HTTP request settles after shutdown.
    requests.set(message.id, () => {
      clearUnlock();
      controller.abort();
    });
    try {
      if (message.operation === 'vault-unlock') registerLogSecret(message.payload?.kek_b64);
      // During a replacement the old port can have a different listener.
      // Only the signed health probe is safe until ownership is established.
      if (message.operation !== 'runtime-health' && (runtime?.services.backend.recovering ||
          runtime?.state.phase !== 'ready')) throw new Error('Local maintenance service is unavailable.');
      if (message.recoveryGeneration !== undefined) {
        // A queued unlock may outlive its backend. Authenticate the current
        // process again before sending anything sensitive over loopback.
        const owner = runtime?.services.backend;
        if (message.operation !== 'vault-unlock' || !owner ||
            owner.generation !== message.recoveryGeneration || !runtime.instanceProof ||
            !await runtime.ownedBackendReady({ retryTimeoutMs: 7000, requestSignal: controller.signal }) ||
            owner.generation !== message.recoveryGeneration || runtime.state.phase !== 'ready' || stopping) {
          throw new Error('Recovered backend is no longer available.');
        }
      }
      if (controller.signal.aborted) return;
      const value = message.operation === 'runtime-health'
        ? await runtime.runtimeHealth(controller.signal)
        : await maintenanceRequest(runtime?.settlement, message.operation, message.payload, controller.signal);
      if (controller.signal.aborted) return;
      if (message.operation === 'vault-unlock' && value?.status === 'unlocked' &&
          /^[a-f0-9]{8}$/.test(value.kid)) {
        runtime.vaultHint = { status: 'locked', kid: value.kid };
      }
      send({type:'maintenance-result', id:message.id, value});
    } catch (error) {
      if (!controller.signal.aborted) send({type:'maintenance-result', id:message.id, error:redactText(error.message)});
    } finally {
      clearUnlock();
      requests.delete(message.id);
    }
    return;
  }
  if (message.type === 'stop') return void stop();
  if (message.type === 'content-ready' && !stopping) return void runtime?.contentReady();
  if (message.type === 'power-suspend' && !stopping) return void runtime?.onPowerSuspend?.();
  if (message.type === 'power-resume' && !stopping) return void runtime?.onPowerResume?.();
  if (message.type === 'tray-background' && !stopping) return void runtime?.onTrayBackground?.();
  if (message.type === 'tray-foreground' && !stopping) return void runtime?.onTrayForeground?.();
  if (message.type !== 'start' || runtime || stopping) return;
  try {
    log = new RotatingLogWriter(message.logPath, {
      maxBytes: 10 * 1024 * 1024,
      maxFiles: 3,
      redact: redactText,
      onError: () => send({ type: 'log-degraded', message: 'Runtime logging paused. Retaining a redacted 64 KiB memory tail.' }),
    });
    // The first queued write opens and hardens the log before any bytes reach
    // disk. Service startup can run concurrently, and close() drains the queue.
    void log.write(`\n--- Desktop runtime ${new Date().toISOString()} ---\n`);
    registerLogSecret(message.vaultBootstrap?.frame?.kek_b64);
    runtime = new SourceRuntime({ log: chunk => void log.write(chunk) });
    runtime.on('status', state => send(state.message ? { ...state, message: redactText(state.message) } : state));
    runtime.on('frontend-recovered', generation => send({ type: 'frontend-recovered', generation }));
    runtime.on('backend-ready', () => send({type:'backend-ready'}));
    runtime.on('backend-recovered', generation => send({ type: 'backend-recovered', generation }));
    await runtime.start(message.config, message.cachePath, message.vaultBootstrap, message.launchOptions);
  } catch (error) {
    send({ phase: 'error', message: redactText(error.message) });
    await runtime?.stop();
  }
});
process.on('disconnect', () => void stop());
for (const signal of ['SIGTERM', 'SIGINT', 'SIGHUP']) process.on(signal, () => void stop());
