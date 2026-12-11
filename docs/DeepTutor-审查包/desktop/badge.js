
// DeepTutor warm-up badge (injected by apply-warmup-badge-patch.py).
// Shows a corner pill while retrieval warm-up runs, then removes itself.
(function () {
  var done = false, pill = null, tries = 0;
  function remove() {
    if (pill) { pill.style.opacity = '0'; setTimeout(function () { pill.remove(); }, 400); pill = null; }
    done = true;
  }
  function show(text) {
    if (!pill) {
      pill = document.createElement('div');
      pill.style.cssText =
        'position:fixed;right:14px;bottom:14px;z-index:2147483000;padding:7px 12px;' +
        'border-radius:999px;font:12px/1.4 "Segoe UI",system-ui;color:#dfe4ee;' +
        'background:rgba(24,30,44,.92);border:1px solid #2b3448;' +
        'box-shadow:0 6px 20px rgba(0,0,0,.35);transition:opacity .4s;pointer-events:none';
      document.body.appendChild(pill);
    }
    pill.textContent = text;
  }
  function tick() {
    if (done) return;
    fetch('/api/warmup', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (s) {
        if (!s) { if (++tries > 3) remove(); else setTimeout(tick, 1500); return; }
        if (s.status === 'ready' || s.status === 'skipped') { remove(); return; }
        if (s.status === 'running' || s.status === 'idle') {
          var p = typeof s.progress === 'number' ? s.progress : 5;
          show('正在预热检索 · ' + (s.stage ? s.stage + ' ' : '') + p + '%');
        }
        setTimeout(tick, 1200);
      })
      .catch(function () { if (++tries > 3) remove(); else setTimeout(tick, 1500); });
  }
  setTimeout(tick, 900);
})();
