import type { ComponentPropsWithoutRef, CSSProperties } from "react";

type SliderProps = Omit<ComponentPropsWithoutRef<"input">, "type" | "value" | "min" | "max"> & {
  min: number;
  max: number;
  value: number;
};

export function Slider({ min, max, value, className = "", style, ...props }: SliderProps) {
  const fraction = max > min ? Math.min(1, Math.max(0, (value - min) / (max - min))) : 0;
  return <input {...props} type="range" min={min} max={max} value={value}
    className={`lk-slider ${className}`} style={{ ...style, "--pct": `${100 * fraction}%` } as CSSProperties} />;
}
