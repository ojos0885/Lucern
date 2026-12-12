/**
 * ADR-VID-200 V2-P2 §4.1 & D-VID-3: 0-Token Automatic Board Flip Watcher.
 *
 * Runs strictly in `NORMAL` ResourceGuard state while the lecture video is visible
 * and playing (never while paused, hidden, minimized, or under memory pressure).
 *
 * Pipeline:
 *   1. Every 4s, capture a coarse 96x54 luma probe (no full-res encode).
 *   2. Trigger a 1.5s settle window when 64-bit dHash Hamming distance >= 7 OR
 *      any 4x4 grid patch luma mean shifts >= 14.
 *   3. Pick the sharpest frame (Laplacian variance) across the settle window,
 *      enforce >= 5s cooldown and <= 60 auto frames/lecture, then perform ONE
 *      full-res net-screen capture and forward it to the sidecar/backend.
 */

export function rgbaOrBgraToGray(buffer, width, height, { bgra = true } = {}) {
  const n = Math.max(0, width * height);
  const gray = new Uint8Array(n);
  if (!buffer || buffer.length < n * 4) return gray;
  for (let i = 0; i < n; i += 1) {
    const off = i * 4;
    const b = bgra ? buffer[off] : buffer[off + 2];
    const g = buffer[off + 1];
    const r = bgra ? buffer[off + 2] : buffer[off];
    gray[i] = Math.round(0.299 * r + 0.587 * g + 0.114 * b);
  }
  return gray;
}

export function computeDHash64FromGray(gray, width, height) {
  if (!gray || width < 9 || height < 8) return 0n;
  // Proper box-averaged 9x8 downsampling prevents single-pixel aliasing on thin math/text strokes
  const means = new Float64Array(8 * 9);
  for (let y = 0; y < 8; y += 1) {
    const y0 = Math.floor((y * height) / 8);
    const y1 = Math.max(y0 + 1, Math.floor(((y + 1) * height) / 8));
    for (let x = 0; x < 9; x += 1) {
      const x0 = Math.floor((x * width) / 9);
      const x1 = Math.max(x0 + 1, Math.floor(((x + 1) * width) / 9));
      let sum = 0;
      let cnt = 0;
      for (let py = y0; py < y1; py += 1) {
        const row = py * width;
        for (let px = x0; px < x1; px += 1) {
          sum += gray[row + px];
          cnt += 1;
        }
      }
      means[y * 9 + x] = cnt > 0 ? sum / cnt : 0;
    }
  }
  let bits = 0n;
  for (let y = 0; y < 8; y += 1) {
    const row = y * 9;
    for (let x = 0; x < 8; x += 1) {
      bits = (bits << 1n) | (means[row + x] > means[row + x + 1] ? 1n : 0n);
    }
  }
  return bits;
}

export function hammingDistance64(a, b) {
  let x = BigInt(a) ^ BigInt(b);
  let count = 0;
  while (x > 0n) {
    count += Number(x & 1n);
    x >>= 1n;
  }
  return count;
}

export function computeGridLumaDelta(prevGray, currGray, width, height) {
  if (!prevGray || !currGray || prevGray.length !== currGray.length || width < 4 || height < 4) {
    return 0;
  }
  const cellW = Math.floor(width / 4);
  const cellH = Math.floor(height / 4);
  let maxDelta = 0;
  for (let gy = 0; gy < 4; gy += 1) {
    for (let gx = 0; gx < 4; gx += 1) {
      let sumDiff = 0;
      let count = 0;
      const y0 = gy * cellH;
      const x0 = gx * cellW;
      for (let y = y0; y < y0 + cellH; y += 1) {
        const row = y * width;
        for (let x = x0; x < x0 + cellW; x += 1) {
          sumDiff += Math.abs(currGray[row + x] - prevGray[row + x]);
          count += 1;
        }
      }
      if (count > 0) {
        const meanDiff = sumDiff / count;
        if (meanDiff > maxDelta) maxDelta = meanDiff;
      }
    }
  }
  return maxDelta;
}

export function computeLaplacianSharpness(gray, width, height) {
  if (!gray || width < 4 || height < 4) return 0;
  const count = (width - 2) * (height - 2);
  let sum = 0;
  let sumSq = 0;
  for (let y = 1; y < height - 1; y += 1) {
    const row = y * width;
    for (let x = 1; x < width - 1; x += 1) {
      const idx = row + x;
      const lap =
        -4 * gray[idx] +
        gray[idx - width] +
        gray[idx + width] +
        gray[idx - 1] +
        gray[idx + 1];
      sum += lap;
      sumSq += lap * lap;
    }
  }
  const mean = sum / count;
  return Math.max(0, sumSq / count - mean * mean);
}

export function createAutoBoardWatcher({
  getContext,
  captureCoarseGray,
  captureFullBoard,
  onBoardCaptured,
  tickMs = 4000,
  settleMs = 1500,
  cooldownMs = 5000,
  dhashThreshold = 7,
  gridDeltaThreshold = 14,
  maxFramesPerLecture = 60,
}) {
  let enabled = true; // D-VID-3: ON by default in NORMAL + playing state (strictly 0-Token)
  let timer = null;
  let active = null;
  let stopped = false;
  let generation = 0;
  let lectureKey = '';
  let capturedCount = 0;
  let lastCaptureAt = 0;
  let lastGray = null;
  let lastHash = null;
  let lastAcceptedHash = null;

  function resetLecture(nextKey = '') {
    generation++;
    active = null;
    clearHistory(nextKey);
  }

  function clearHistory(nextKey) {
    lectureKey = String(nextKey || '');
    capturedCount = 0;
    lastCaptureAt = 0;
    lastGray = null;
    lastHash = null;
    lastAcceptedHash = null;
  }

  async function tickOnce(nowMs = Date.now()) {
    if (!enabled || stopped || active) return { captured: false, reason: 'disabled_or_busy' };
    const token = { generation };
    active = token;
    const current = () => enabled && !stopped && token.generation === generation && active === token;
    const stale = { captured: false, reason: 'interrupted' };
    try {
      const ctx = await getContext();
      if (!current()) return stale;
      if (!ctx?.visible || ctx.minimized || !ctx.playing || !ctx.lectureKey) {
        return { captured: false, reason: 'inactive' };
      }
      if (String(ctx.resourceGuardLevel || 'NORMAL').toUpperCase() !== 'NORMAL') {
        return { captured: false, reason: 'resource_pressure' };
      }
      const { lectureKey: key, webContents, navigationId, boardGeneration } = ctx;
      const matches = next => current() && next?.visible && !next.minimized && next.playing &&
        String(next.resourceGuardLevel || 'NORMAL').toUpperCase() === 'NORMAL' &&
        next.lectureKey === key && next.webContents === webContents &&
        next.navigationId === navigationId && next.boardGeneration === boardGeneration &&
        (!ctx.isCurrent || ctx.isCurrent());
      if (!matches(ctx)) return stale;
      if (key !== lectureKey) clearHistory(key);
      if (capturedCount >= maxFramesPerLecture) {
        return { captured: false, reason: 'max_frames_reached' };
      }
      if (lastCaptureAt > 0 && nowMs - lastCaptureAt < cooldownMs) {
        return { captured: false, reason: 'cooldown' };
      }
      const probe = await captureCoarseGray(ctx);
      if (!matches(ctx)) return stale;
      if (!probe || !probe.gray || !probe.width || !probe.height) {
        return { captured: false, reason: 'no_probe' };
      }
      const currHash = computeDHash64FromGray(probe.gray, probe.width, probe.height);
      const isFirst = lastGray === null || lastHash === null;
      const dist = isFirst ? 64 : hammingDistance64(lastHash, currHash);
      const gridDelta = isFirst
        ? 100
        : computeGridLumaDelta(lastGray, probe.gray, probe.width, probe.height);

      if (!isFirst && dist < dhashThreshold && gridDelta < gridDeltaThreshold) {
        return { captured: false, reason: 'static_scene', dist, gridDelta };
      }

      // 1.5s settle window: take two samples to pick sharpest stable slide
      let bestProbe = probe;
      let bestSharp = computeLaplacianSharpness(probe.gray, probe.width, probe.height);
      if (settleMs > 0) {
        const half = Math.max(10, Math.floor(settleMs / 2));
        for (let step = 0; step < 2; step += 1) {
          await new Promise((r) => setTimeout(r, half));
          if (!matches(ctx) || !matches(await getContext())) {
            return { captured: false, reason: 'interrupted_during_settle' };
          }
          const nextProbe = await captureCoarseGray(ctx);
          if (!matches(ctx)) return stale;
          if (nextProbe?.gray) {
            const sharp = computeLaplacianSharpness(nextProbe.gray, nextProbe.width, nextProbe.height);
            if (sharp >= bestSharp) {
              bestSharp = sharp;
              bestProbe = nextProbe;
            }
          }
        }
      }

      const settledHash = computeDHash64FromGray(bestProbe.gray, bestProbe.width, bestProbe.height);
      if (lastAcceptedHash !== null && hammingDistance64(lastAcceptedHash, settledHash) <= 5) {
        return { captured: false, reason: 'duplicate_after_settle' };
      }

      if (!matches(ctx) || !matches(await getContext())) return stale;
      const fullFrame = await captureFullBoard(ctx);
      if (!matches(ctx) || !matches(await getContext())) return stale;
      if (!fullFrame || !fullFrame.base64) {
        return { captured: false, reason: 'full_capture_empty' };
      }
      const delivered = await Promise.resolve(
        onBoardCaptured({
          ...fullFrame,
          lectureKey: key, navigationId, boardGeneration,
          autoCaptured: true,
          sharpness: Math.round(bestSharp * 10) / 10,
          dhash: settledHash.toString(16).padStart(16, '0'),
        }),
      );
      if (delivered === false || !matches(ctx)) return stale;
      lastGray = bestProbe.gray;
      lastHash = settledHash;
      lastAcceptedHash = settledHash;
      lastCaptureAt = Date.now();
      capturedCount += 1;
      return { captured: true, capturedCount, sharpness: bestSharp };
    } finally {
      if (active === token) active = null;
    }
  }

  function start() {
    stopped = false;
    if (timer) return;
    timer = setInterval(() => {
      void tickOnce().catch(() => {});
    }, Math.max(500, tickMs));
    timer.unref?.();
  }

  function stop() {
    stopped = true;
    generation++;
    active = null;
    if (timer) {
      clearInterval(timer);
      timer = null;
    }
  }

  function setEnabled(next) {
    enabled = Boolean(next);
    if (enabled) start();
    else stop();
  }

  return {
    start,
    stop,
    setEnabled,
    isEnabled: () => enabled,
    resetLecture,
    tickOnce,
    getCapturedCount: () => capturedCount,
  };
}
