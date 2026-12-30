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
