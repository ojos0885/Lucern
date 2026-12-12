import { maintenanceRequest } from './backup-host.mjs';
import { redactText, registerLogSecret } from './log-redactor.mjs';
import { RotatingLogWriter } from './rotating-log.mjs';
import { SourceRuntime } from './runtime.mjs';

let runtime;
let log;
let stopping = false;
function send(value) { if (process.connected) process.send(value); }

async function stop() {
  if (stopping) return;
  stopping = true;
  await runtime?.stop();
  await log?.close();
  process.exit(0);
}

process.on('message', async message => {
  if (message.type === 'maintenance' && !stopping) {
    if (message.operation === 'vault-unlock') registerLogSecret(message.payload?.kek_b64);
    try {
      const value = message.operation === 'runtime-health'
        ? await runtime.runtimeHealth()
        : await maintenanceRequest(runtime?.settlement, message.operation, message.payload);
      send({type:'maintenance-result', id:message.id, value});
    } catch (error) { send({type:'maintenance-result', id:message.id, error:redactText(error.message)}); }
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
      onError: error => { send({ phase: 'error', message: redactText(error.message) }); void stop(); },
    });
    await log.open();
    if (stopping) return;
    log.write(`\n--- Desktop runtime ${new Date().toISOString()} ---\n`);
    registerLogSecret(message.vaultBootstrap?.frame?.kek_b64);
    runtime = new SourceRuntime({ log: chunk => void log.write(chunk) });
    runtime.on('status', state => send(state.message ? { ...state, message: redactText(state.message) } : state));
    runtime.on('backend-ready', () => send({type:'backend-ready'}));
    await runtime.start(message.config, message.cachePath, message.vaultBootstrap, message.launchOptions);
  } catch (error) {
    send({ phase: 'error', message: redactText(error.message) });
    await runtime?.stop();
  }
});
process.on('disconnect', () => void stop());
for (const signal of ['SIGTERM', 'SIGINT', 'SIGHUP']) process.on(signal, () => void stop());
