// Release unread loopback responses without making a shutdown, timeout or
// denied operation wait on the peer. Call only when the body is not needed.
export async function discardResponse(response) {
  try { await response?.body?.cancel(); }
  catch { /* The stream may already be closed by a transport abort. */ }
}

// A VPN or network service restart can invalidate the partition itself.
// Refresh on wake without holding up resume. Proxy changes still reset strictly.
export async function resetConnectionsOnResume(getSession) {
  try { await getSession()?.closeAllConnections?.(); }
  catch { /* Resume must still reach the backend and renderer. */ }
}

// A disappearing partition or a busy disk cache must not block OOM teardown.
// User-requested data clearing and proxy resets still surface their own errors.
export async function runPressureCleanup(reclaim) {
  try { await reclaim(); }
  catch { /* Automatic reclamation is best effort. */ }
}

// Electron cannot cancel a native cache clear. A stalled network process
// must not hold the update reservation or block shutdown.
export async function clearUpdateCache(app, clear) {
  let timer, stop;
  const deadline = new Promise(resolve => {
    stop = resolve;
    timer = setTimeout(resolve, 2000);
  });
  app.once('before-quit', stop);
  try { await Promise.race([runPressureCleanup(clear), deadline]); }
  finally {
    clearTimeout(timer);
    app.removeListener('before-quit', stop);
  }
}
