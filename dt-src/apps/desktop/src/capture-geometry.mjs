/**
 * Pure multi-monitor high-DPI geometry math for global region screenshot capture.
 *
 * Correctly handles Windows 100% / 125% / 150% / 200% (and fractional) per-monitor
 * DPI scaling, negative secondary monitor coordinates, and physical pixel cropping.
 */

export const MIN_CAPTURE_DIP_SIZE = 6;

function clamp(value, min, max) {
  if (!Number.isFinite(value)) return min;
  return Math.max(min, Math.min(max, value));
}

/**
 * Normalize a drag selection (possibly dragged right-to-left or bottom-to-top)
 * into a positive `{ x, y, width, height }` rectangle.
 */
export function normalizeSelectionRect(raw) {
  if (!raw || typeof raw !== 'object') return null;
  let x;
  let y;
  let width;
  let height;
  if (
    Number.isFinite(raw.startX) &&
    Number.isFinite(raw.startY) &&
    Number.isFinite(raw.endX) &&
    Number.isFinite(raw.endY)
  ) {
    x = Math.min(raw.startX, raw.endX);
    y = Math.min(raw.startY, raw.endY);
    width = Math.abs(raw.endX - raw.startX);
    height = Math.abs(raw.endY - raw.startY);
  } else if (
    Number.isFinite(raw.x) &&
    Number.isFinite(raw.y) &&
    Number.isFinite(raw.width) &&
    Number.isFinite(raw.height)
  ) {
    x = raw.width < 0 ? raw.x + raw.width : raw.x;
    y = raw.height < 0 ? raw.y + raw.height : raw.y;
    width = Math.abs(raw.width);
    height = Math.abs(raw.height);
  } else {
    return null;
  }
  return { x, y, width, height };
}

/**
 * Compute bounding box spanning all connected displays in Electron DIP space.
 */
export function computeVirtualDesktopBounds(displays = []) {
  const valid = (Array.isArray(displays) ? displays : []).filter(
    d => d?.bounds && Number.isFinite(d.bounds.x) && Number.isFinite(d.bounds.y) && d.bounds.width > 0 && d.bounds.height > 0,
  );
  if (valid.length === 0) {
    return { x: 0, y: 0, width: 1920, height: 1080 };
  }
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  for (const d of valid) {
    minX = Math.min(minX, d.bounds.x);
    minY = Math.min(minY, d.bounds.y);
    maxX = Math.max(maxX, d.bounds.x + d.bounds.width);
    maxY = Math.max(maxY, d.bounds.y + d.bounds.height);
  }
  return {
    x: Math.round(minX),
    y: Math.round(minY),
    width: Math.max(1, Math.round(maxX - minX)),
    height: Math.max(1, Math.round(maxY - minY)),
  };
}

/**
 * Compute ideal physical capture thumbnail dimensions for a display given its DPI scaleFactor.
 */
export function computeDisplayCaptureSize(display) {
  const bounds = display?.bounds ?? { width: 1920, height: 1080 };
  const scale = Number.isFinite(display?.scaleFactor) && display.scaleFactor > 0 ? display.scaleFactor : 1;
  return {
    width: Math.max(1, Math.round(bounds.width * scale)),
    height: Math.max(1, Math.round(bounds.height * scale)),
    scaleFactor: scale,
  };
}

/**
 * Map a display-local DIP selection rectangle to exact physical pixel crop bounds
 * inside a captured `nativeImage` of size `imageSize`.
 *
 * Uses `imageSize / display.bounds` when `imageSize` is provided so fractional DPI
 * (125%, 150%) and thumbnail size clamping never introduce coordinate drift.
 */
export function computePhysicalCropRect(rawSelection, display, imageSize) {
  const selection = normalizeSelectionRect(rawSelection);
  if (!selection) return null;
  if (selection.width < MIN_CAPTURE_DIP_SIZE || selection.height < MIN_CAPTURE_DIP_SIZE) {
    return null;
  }

  const bounds = display?.bounds;
  if (!bounds || !Number.isFinite(bounds.width) || !Number.isFinite(bounds.height) || bounds.width <= 0 || bounds.height <= 0) {
    return null;
  }

  const scaleFactor = Number.isFinite(display?.scaleFactor) && display.scaleFactor > 0 ? display.scaleFactor : 1;
  const imgW = Number.isFinite(imageSize?.width) && imageSize.width > 0
    ? Math.round(imageSize.width)
    : Math.round(bounds.width * scaleFactor);
  const imgH = Number.isFinite(imageSize?.height) && imageSize.height > 0
    ? Math.round(imageSize.height)
    : Math.round(bounds.height * scaleFactor);

  if (imgW <= 0 || imgH <= 0) return null;

  const scaleX = imgW / bounds.width;
  const scaleY = imgH / bounds.height;

  // Clamp selection inside display local DIP space first
  const localLeft = clamp(selection.x, 0, bounds.width);
  const localTop = clamp(selection.y, 0, bounds.height);
  const localRight = clamp(selection.x + selection.width, 0, bounds.width);
  const localBottom = clamp(selection.y + selection.height, 0, bounds.height);

  if (localRight - localLeft < MIN_CAPTURE_DIP_SIZE || localBottom - localTop < MIN_CAPTURE_DIP_SIZE) {
    return null;
  }

  const physX = clamp(Math.round(localLeft * scaleX), 0, imgW - 1);
  const physY = clamp(Math.round(localTop * scaleY), 0, imgH - 1);
  const physRight = clamp(Math.round(localRight * scaleX), physX + 1, imgW);
  const physBottom = clamp(Math.round(localBottom * scaleY), physY + 1, imgH);

  return {
    x: physX,
    y: physY,
    width: Math.max(1, physRight - physX),
    height: Math.max(1, physBottom - physY),
    scaleX,
    scaleY,
  };
}

/**
 * Given a selection in virtual desktop DIP coordinates, find the display with maximum
 * intersection area and return the display plus display-local DIP selection rect.
 */
export function mapVirtualSelectionToDisplay(rawVirtualSelection, displays = []) {
  const rect = normalizeSelectionRect(rawVirtualSelection);
  if (!rect || !Array.isArray(displays) || displays.length === 0) return null;

  let best = null;
  let bestArea = 0;

  for (const display of displays) {
    const b = display?.bounds;
    if (!b || b.width <= 0 || b.height <= 0) continue;
    const left = Math.max(rect.x, b.x);
    const top = Math.max(rect.y, b.y);
    const right = Math.min(rect.x + rect.width, b.x + b.width);
    const bottom = Math.min(rect.y + rect.height, b.y + b.height);
    const area = Math.max(0, right - left) * Math.max(0, bottom - top);
    if (area > bestArea) {
      bestArea = area;
      best = {
        display,
        localRect: {
          x: left - b.x,
          y: top - b.y,
          width: right - left,
          height: bottom - top,
        },
      };
    }
  }

  if (!best || best.localRect.width < MIN_CAPTURE_DIP_SIZE || best.localRect.height < MIN_CAPTURE_DIP_SIZE) {
    return null;
  }
  return best;
}

/**
 * Compute a safe screen position for the floating result widget near the selection
 * without clipping off the edge of the display's `workArea`.
 */
export function computeFloatingWidgetBounds(selectionDip, display, widgetSize = { width: 440, height: 348 }) {
  const area = display?.workArea ?? display?.bounds ?? { x: 0, y: 0, width: 1280, height: 800 };
  const w = Math.min(widgetSize.width, Math.max(320, area.width - 24));
  const h = Math.min(widgetSize.height, Math.max(240, area.height - 24));
  const anchorX = Number.isFinite(selectionDip?.x) ? (display?.bounds?.x ?? 0) + selectionDip.x + (selectionDip.width ?? 0) / 2 : area.x + area.width / 2;
  const anchorBottom = Number.isFinite(selectionDip?.y) ? (display?.bounds?.y ?? 0) + selectionDip.y + (selectionDip.height ?? 0) : area.y + area.height / 2;
  const anchorTop = Number.isFinite(selectionDip?.y) ? (display?.bounds?.y ?? 0) + selectionDip.y : area.y + area.height / 2;

  let x = Math.round(anchorX - w / 2);
  let y = Math.round(anchorBottom + 14);
  if (y + h > area.y + area.height - 12) {
    y = Math.round(anchorTop - h - 14);
  }
  x = clamp(x, area.x + 12, area.x + area.width - w - 12);
  y = clamp(y, area.y + 12, area.y + area.height - h - 12);
  return { x, y, width: w, height: h };
}
