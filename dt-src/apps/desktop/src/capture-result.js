(() => {
  const widgetTitle = document.getElementById('widget-title');
  const copiedBadge = document.getElementById('copied-badge');
  const toggleOriginalBtn = document.getElementById('toggle-original');
  const pinBtn = document.getElementById('pin-btn');
  const closeBtn = document.getElementById('close-btn');
  const originalPane = document.getElementById('original-pane');
  const originalImg = document.getElementById('original-img');
  const loadingPane = document.getElementById('loading-pane');
  const loadingText = document.getElementById('loading-text');
  const ocrPane = document.getElementById('ocr-pane');
  const latexOutput = document.getElementById('latex-output');
  const fallbackPane = document.getElementById('fallback-pane');
  const fallbackMsg = document.getElementById('fallback-msg');
  const fallbackPath = document.getElementById('fallback-path');
  const copyBtn = document.getElementById('copy-btn');
  const askBtn = document.getElementById('ask-btn');
  const delimButtons = Array.from(document.querySelectorAll('.delim-btn'));

  let state = {
    language: 'zh',
    mode: 'inline-dollar',
    coreLatex: '',
    formattedByMode: {},
    pinned: false,
    showOriginal: false,
    fallback: false,
    savedPath: '',
  };
  let copiedTimer = null;
  let lastAnnouncement = '';

  function copyText(key) {
    const zh = state.language !== 'en';
    const dict = zh
      ? {
          title: '澄灯截题',
          showOriginal: 'Show Original · 原图',
          hideOriginal: '隐藏原图',
          recognizing: '正在识别公式与题干…',
          copied: 'COPIED',
          copyLatex: '复制 LaTeX',
          askLucern: '发往 Lucern 深入讲解',
          askFallback: '发送截图至主窗口提问',
          offlineFallback: '当前未配置视觉模型或本地服务离线，已自动保存截图，可直接发往主窗口提问。',
          pinLabel: '固定浮窗',
        }
      : {
          title: 'Lucern Snip',
          showOriginal: 'Show Original',
          hideOriginal: 'Hide Original',
          recognizing: 'Recognizing formula & problem…',
          copied: 'COPIED',
          copyLatex: 'Copy LaTeX',
          askLucern: 'Send to Lucern',
          askFallback: 'Send Screenshot to Main Window',
          offlineFallback: 'Vision model unavailable or offline. Screenshot saved — send directly to Lucern to ask.',
          pinLabel: 'Pin floating window',
        };
    return dict[key] || key;
  }

  function flashCopied() {
    clearTimeout(copiedTimer);
    let label = copyText('copied');
    if (label === lastAnnouncement) label += '\u00A0';
    lastAnnouncement = label;
    copiedBadge.textContent = '';
    copiedBadge.classList.add('visible');
    requestAnimationFrame(() => {
      copiedBadge.textContent = label;
    });
    copiedTimer = setTimeout(() => {
      copiedBadge.classList.remove('visible');
      copiedBadge.textContent = '';
    }, 2400);
  }

  function applyMode(nextMode, autoCopy = true) {
    state.mode = nextMode;
    for (const btn of delimButtons) {
      btn.setAttribute('aria-pressed', String(btn.dataset.mode === nextMode));
    }
    const text = state.formattedByMode?.[nextMode] ?? latexOutput.value;
    latexOutput.value = text;
    if (autoCopy && text) {
      void window.captureResult?.copyLatex?.(nextMode, text).then(res => {
        if (res?.ok) flashCopied();
      });
    }
  }

  function syncOriginalToggle() {
    originalPane.hidden = !state.showOriginal;
    toggleOriginalBtn.setAttribute('aria-pressed', String(state.showOriginal));
    toggleOriginalBtn.textContent = state.showOriginal ? copyText('hideOriginal') : copyText('showOriginal');
  }

  function renderUpdate(payload) {
    if (!payload || typeof payload !== 'object') return;
    if (payload.theme === 'dark' || payload.theme === 'light') {
      document.documentElement.dataset.theme = payload.theme;
    }
    if (payload.language) {
      state.language = payload.language;
      document.documentElement.lang = payload.language === 'en' ? 'en' : 'zh';
    }
    widgetTitle.textContent = copyText('title');
    pinBtn.setAttribute('aria-label', copyText('pinLabel'));
    pinBtn.setAttribute('title', copyText('pinLabel'));
    loadingText.textContent = copyText('recognizing');
    copyBtn.textContent = copyText('copyLatex');

    if (payload.imageDataUrl) {
      originalImg.src = payload.imageDataUrl;
    }
    if (typeof payload.savedPath === 'string') {
      state.savedPath = payload.savedPath;
    }

    if (payload.phase === 'loading') {
      loadingPane.hidden = false;
      ocrPane.hidden = true;
      fallbackPane.hidden = true;
      copyBtn.hidden = true;
      askBtn.disabled = true;
      askBtn.textContent = copyText('askLucern');
      state.showOriginal = false;
      syncOriginalToggle();
      return;
    }

    loadingPane.hidden = true;
    askBtn.disabled = false;
    if (payload.ok && payload.coreLatex) {
      state.fallback = false;
      state.coreLatex = payload.coreLatex;
      state.formattedByMode = payload.formattedByMode || {};
      ocrPane.hidden = false;
      fallbackPane.hidden = true;
      copyBtn.hidden = false;
      askBtn.textContent = copyText('askLucern');
      applyMode(payload.delimiterMode || state.mode || 'inline-dollar', false);
      if (payload.autoCopied) flashCopied();
      syncOriginalToggle();
      return;
    }

    // Graceful offline / no-model degradation (never white-screen error!)
    state.fallback = true;
    ocrPane.hidden = true;
    fallbackPane.hidden = false;
    copyBtn.hidden = true;
    fallbackMsg.textContent = copyText('offlineFallback');
    fallbackPath.textContent = state.savedPath || '';
    askBtn.textContent = copyText('askFallback');
    state.showOriginal = true;
    syncOriginalToggle();
  }

  window.captureResult?.onUpdate?.(renderUpdate);

  toggleOriginalBtn.addEventListener('click', () => {
    state.showOriginal = !state.showOriginal;
    syncOriginalToggle();
  });

  pinBtn.addEventListener('click', () => {
    state.pinned = !state.pinned;
    pinBtn.setAttribute('aria-pressed', String(state.pinned));
    void window.captureResult?.setPinned?.(state.pinned);
  });

  closeBtn.addEventListener('click', () => {
    window.captureResult?.close?.();
  });

  for (const btn of delimButtons) {
    btn.addEventListener('click', () => {
      const mode = btn.dataset.mode || 'inline-dollar';
      applyMode(mode, true);
    });
  }

  copyBtn.addEventListener('click', () => {
    const text = latexOutput.value.trim();
    if (!text) return;
    void window.captureResult?.copyLatex?.(state.mode, text).then(res => {
      if (res?.ok) flashCopied();
    });
  });

  askBtn.addEventListener('click', () => {
    void window.captureResult?.sendToLucern?.({
      latex: state.fallback ? '' : latexOutput.value.trim(),
      coreLatex: state.coreLatex,
      delimiterMode: state.mode,
      fallback: state.fallback,
      savedPath: state.savedPath,
    });
  });

  window.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      event.preventDefault();
      window.captureResult?.close?.();
    }
  });
})();
