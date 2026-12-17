(() => {
  const selectionEl = document.getElementById('selection');
  const sizeTag = document.getElementById('size-tag');
  const hintEl = document.getElementById('hint');
  const canvas = document.getElementById('backdrop');
  const ctx = canvas.getContext('2d');

  let displayId = null;
  let dragging = false;
  let startX = 0;
  let startY = 0;
  let curX = 0;
  let curY = 0;

  function drawDimBackdrop(imageUrl) {
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
    if (imageUrl) {
      const img = new Image();
      img.onload = () => {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        ctx.fillStyle = 'rgba(18, 15, 12, 0.24)';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
      };
      img.src = imageUrl;
    } else {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = 'rgba(18, 15, 12, 0.24)';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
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
