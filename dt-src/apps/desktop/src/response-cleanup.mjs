// Release unread loopback responses without making a shutdown, timeout or
// denied operation wait on the peer. Call only when the body is not needed.
export async function discardResponse(response) {
  try { await response?.body?.cancel(); }
  catch { /* The stream may already be closed by a transport abort. */ }
}
