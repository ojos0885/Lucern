// Next's production server loads its routing and rendering modules on first request.
// Persist their V8 bytecode after that response, including on Windows where the
// owning desktop may close the Job before Node receives a normal exit event.
const path = require('node:path');
if (path.basename(process.argv[1] || '') === 'server.js') {
  require('./desktop-node-resolutions.cjs').install(path.dirname(process.argv[1]));
}
const { channel } = require('node:diagnostics_channel');
const { flushCompileCache } = require('node:module');

if (typeof flushCompileCache === 'function' && process.env.NODE_COMPILE_CACHE) {
  const responses = channel('http.server.response.finish');
  const save = () => {
    responses.unsubscribe(save);
    setTimeout(() => { try { flushCompileCache(); } catch { /* An unwritable cache is optional. */ } }, 10000).unref();
  };
  responses.subscribe(save);
}
