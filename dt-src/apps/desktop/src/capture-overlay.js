(() => {
  const selectionEl = document.getElementById('selection');
  const sizeTag = document.getElementById('size-tag');
  const hintEl = document.getElementById('hint');
  const canvas = document.getElementById('backdrop');
  const ctx = canvas.getContext('2d');

  let displayId = null;
  let dragging = false;
  let activePointerId = null;
  let startX = 0;
  let startY = 0;
  let curX = 0;
  let curY = 0;
  let loadedBackdropImg = null;

  function renderBackdrop(selectionRect = null) {
    const dpr = Math.max(1, window.devicePixelRatio || 1);
    const cssW = Math.max(1, window.innerWidth);
    const cssH = Math.max(1, window.innerHeight);
    const targetW = Math.round(cssW * dpr);
    const targetH = Math.round(cssH * dpr);
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, cssW, cssH);
    if (loadedBackdropImg) {
      ctx.drawImage(loadedBackdropImg, 0, 0, cssW, cssH);
    }
    ctx.fillStyle = 'rgba(18, 15, 12, 0.28)';
    ctx.fillRect(0, 0, cssW, cssH);

    // Keep the actively selected formula region bright & crisp (Mathpix cutout)
    if (selectionRect && selectionRect.width > 0 && selectionRect.height > 0) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(selectionRect.x, selectionRect.y, selectionRect.width, selectionRect.height);
      ctx.clip();
      ctx.clearRect(selectionRect.x, selectionRect.y, selectionRect.width, selectionRect.height);
      if (loadedBackdropImg) {
        ctx.drawImage(loadedBackdropImg, 0, 0, cssW, cssH);
      }
      ctx.restore();
    }
  }

  function drawDimBackdrop(imageUrl) {
    loadedBackdropImg = null;
    if (imageUrl) {
      const img = new Image();
      img.onload = () => {
        loadedBackdropImg = img;
        renderBackdrop();
      };
      img.onerror = () => {
        loadedBackdropImg = null;
        renderBackdrop();
      };
      img.src = imageUrl;
    } else {
      renderBackdrop();
    }
  }

  function updateBox() {
    const x = Math.min(startX, curX);
    const y = Math.min(startY, curY);
    const w = Math.abs(curX - startX);
    const h = Math.abs(curY - startY);
    selectionEl.style.left = `${x}px`;
    selectionEl.style.top = `${y}px`;
    selectionEl.style.width = `${w}px`;
    selectionEl.style.height = `${h}px`;
    sizeTag.textContent = `${Math.round(w)} × ${Math.round(h)}`;
    sizeTag.style.top = y < 30 ? '6px' : '-26px';
    renderBackdrop({ x, y, width: w, height: h });
  }

  window.captureOverlay?.onInit?.(payload => {
    displayId = payload?.displayId ?? null;
    const zh = payload?.language !== 'en';
    hintEl.textContent = zh
      ? '拖动框选公式或题目区域 · Esc / 右键取消'
      : 'Drag to select formula or problem · Esc or Right-click to cancel';
    drawDimBackdrop(payload?.previewDataUrl || '');
  });

  window.addEventListener('pointerdown', event => {
    if (event.button === 2) {
      window.captureOverlay?.cancel?.();
      return;
    }
    if (event.button !== 0) return;
    dragging = true;
    activePointerId = event.pointerId;
    try { document.documentElement.setPointerCapture?.(event.pointerId); } catch {}
    startX = event.clientX;
    startY = event.clientY;
    curX = startX;
    curY = startY;
    selectionEl.hidden = false;
    hintEl.hidden = true;
    updateBox();
  });

  window.addEventListener('pointermove', event => {
    if (!dragging) return;
    curX = event.clientX;
    curY = event.clientY;
    updateBox();
  });

  window.addEventListener('pointerup', event => {
    if (!dragging) return;
    dragging = false;
    if (activePointerId !== null) {
      try { document.documentElement.releasePointerCapture?.(activePointerId); } catch {}
      activePointerId = null;
    }
    curX = event.clientX;
    curY = event.clientY;
    const x = Math.min(startX, curX);
    const y = Math.min(startY, curY);
    const width = Math.abs(curX - startX);
    const height = Math.abs(curY - startY);
    if (width < 6 || height < 6) {
      window.captureOverlay?.cancel?.();
      return;
    }
    window.captureOverlay?.completeSelection?.({
      displayId,
      rect: { x, y, width, height },
    });
  });

  window.addEventListener('pointercancel', () => {
    if (!dragging) return;
    dragging = false;
    if (activePointerId !== null) {
      try { document.documentElement.releasePointerCapture?.(activePointerId); } catch {}
      activePointerId = null;
    }
    selectionEl.hidden = true;
    hintEl.hidden = false;
    renderBackdrop();
  });

  window.addEventListener('resize', () => {
    if (dragging) {
      updateBox();
    } else {
      renderBackdrop();
    }
  });

  window.addEventListener('contextmenu', event => {
    event.preventDefault();
    window.captureOverlay?.cancel?.();
  });

  window.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      event.preventDefault();
      window.captureOverlay?.cancel?.();
    }
  });
})();
