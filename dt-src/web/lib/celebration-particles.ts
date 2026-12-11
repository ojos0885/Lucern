/**
 * Zero-dependency HTML5 Canvas physics celebration burst engine
 * (inspired by `catdad/canvas-confetti`, tuned to TARN's ink-gold & celadon palette).
 *
 * Strictly respects `prefers-reduced-motion: reduce` and automatically tears down
 * its transient pointer-events-none overlay canvas once particles settle.
 */

export type CelebrationKind =
  | "level_up"
  | "boss_defeat"
  | "daily_seal"
  | "breakthrough"
  | "secret_reveal";

interface Particle {
  x: number;
  y: number;
  vx: number;
  vy: number;
  size: number;
  rotation: number;
  vRot: number;
  alpha: number;
  decay: number;
  color: string;
  shape: "petal" | "spark" | "ring";
}

const PALETTES: Record<CelebrationKind, readonly string[]> = {
  level_up: ["#f59e0b", "#fbbf24", "#0f766e", "#38bdf8", "#fef3c7"],
  boss_defeat: ["#10b981", "#f59e0b", "#6366f1", "#fde68a", "#34d399"],
  daily_seal: ["#b91c1c", "#d97706", "#f59e0b", "#fef3c7"],
  breakthrough: ["#10b981", "#14b8a6", "#38bdf8", "#a7f3d0"],
  secret_reveal: ["#c084fc", "#f59e0b", "#38bdf8", "#f0abfc"],
};

export interface CelebrationConfig {
  particleCount: number;
  spreadDeg: number;
  originX: number;
  originY: number;
  colors: readonly string[];
}

export function resolveCelebrationConfig(kind: CelebrationKind): CelebrationConfig {
  const colors = PALETTES[kind] ?? PALETTES.level_up;
  switch (kind) {
    case "boss_defeat":
      return { particleCount: 54, spreadDeg: 110, originX: 0.5, originY: 0.42, colors };
    case "secret_reveal":
      return { particleCount: 48, spreadDeg: 130, originX: 0.5, originY: 0.16, colors };
    case "daily_seal":
      return { particleCount: 34, spreadDeg: 85, originX: 0.5, originY: 0.5, colors };
    case "breakthrough":
      return { particleCount: 38, spreadDeg: 95, originX: 0.52, originY: 0.48, colors };
    case "level_up":
    default:
      return { particleCount: 42, spreadDeg: 90, originX: 0.82, originY: 0.85, colors };
  }
}

export function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return true;
  }
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/**
 * Triggers a crisp, short-lived (~1.4s) ink-gold canvas particle burst.
 * Safe no-op during SSR, reduced-motion, or headless environments without 2D context.
 */
export function triggerCelebrationBurst(
  kind: CelebrationKind,
  origin?: { x?: number; y?: number },
): boolean {
  if (typeof window === "undefined" || typeof document === "undefined") return false;
  if (prefersReducedMotion()) return false;

  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  if (!ctx) return false;

  const cfg = resolveCelebrationConfig(kind);
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const width = window.innerWidth;
  const height = window.innerHeight;
  canvas.width = Math.max(1, Math.floor(width * dpr));
  canvas.height = Math.max(1, Math.floor(height * dpr));
  canvas.style.cssText =
    "position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;z-index:120;";
  canvas.setAttribute("aria-hidden", "true");
  canvas.setAttribute("data-celebration-kind", kind);
  ctx.scale(dpr, dpr);
  document.body.appendChild(canvas);

  const ox = (origin?.x ?? cfg.originX) * width;
  const oy = (origin?.y ?? cfg.originY) * height;
  const spreadRad = (cfg.spreadDeg * Math.PI) / 180;

  const particles: Particle[] = [];
  for (let i = 0; i < cfg.particleCount; i += 1) {
    const angle = -Math.PI / 2 + (Math.random() - 0.5) * spreadRad;
    const speed = 3.2 + Math.random() * 6.4;
    particles.push({
      x: ox + (Math.random() - 0.5) * 18,
      y: oy + (Math.random() - 0.5) * 12,
      vx: Math.cos(angle) * speed,
      vy: Math.sin(angle) * speed - 1.2,
      size: 3.5 + Math.random() * 4.5,
      rotation: Math.random() * Math.PI * 2,
      vRot: (Math.random() - 0.5) * 0.22,
      alpha: 1,
      decay: 0.012 + Math.random() * 0.011,
      color: cfg.colors[i % cfg.colors.length],
      shape: i % 5 === 0 ? "spark" : "petal",
    });
  }

  let ringRadius = 10;
  let ringAlpha = 0.55;
  let frameCount = 0;
  const maxFrames = 95;

  const tick = () => {
    frameCount += 1;
    ctx.clearRect(0, 0, width, height);

    if (ringAlpha > 0.02) {
      ringRadius += 4.2;
      ringAlpha *= 0.91;
      ctx.save();
      ctx.beginPath();
      ctx.arc(ox, oy, ringRadius, 0, Math.PI * 2);
      ctx.strokeStyle = cfg.colors[0];
      ctx.globalAlpha = ringAlpha;
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.restore();
    }

    let alive = 0;
    for (const p of particles) {
      p.vx *= 0.982;
      p.vy = p.vy * 0.985 + 0.16;
      p.x += p.vx;
      p.y += p.vy;
      p.rotation += p.vRot;
      p.alpha -= p.decay;
      if (p.alpha <= 0.02) continue;
      alive += 1;

      ctx.save();
      ctx.translate(p.x, p.y);
      ctx.rotate(p.rotation);
      ctx.globalAlpha = Math.max(0, p.alpha);
      ctx.fillStyle = p.color;
      if (p.shape === "spark") {
        ctx.beginPath();
        ctx.arc(0, 0, p.size * 0.45, 0, Math.PI * 2);
        ctx.fill();
      } else {
        ctx.beginPath();
        ctx.ellipse(0, 0, p.size, p.size * 0.48, 0, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.restore();
    }

    if (alive > 0 && frameCount < maxFrames) {
      requestAnimationFrame(tick);
    } else {
      canvas.remove();
    }
  };

  requestAnimationFrame(tick);
  return true;
}
