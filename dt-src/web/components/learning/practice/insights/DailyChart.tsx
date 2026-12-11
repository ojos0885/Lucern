import { useId, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { PracticeAnalytics, PracticeMetric } from "@/lib/practice-api";
import { number, dateLabel } from "./format";

export function DailyChart({
  rows,
  metric,
  color,
  label,
  style,
}: {
  rows: PracticeAnalytics["daily"];
  metric: PracticeMetric;
  color: string;
  label: string;
  style: "line" | "bars";
}) {
  const { t } = useTranslation();
  const id = useId();
  const container = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(600);
  const [selected, setSelected] = useState<string | null>(null);
  useEffect(() => {
    const node = container.current;
    if (!node) return;
    let timerId: number | null = null;
    let rafId: number | null = null;
    const observer = new ResizeObserver((entries) => {
      const rawWidth = entries[0]?.contentRect?.width;
      if (typeof rawWidth !== "number" || !Number.isFinite(rawWidth)) return;
      const nextWidth = Math.max(240, Math.round(rawWidth));
      if (timerId !== null) window.clearTimeout(timerId);
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      timerId = window.setTimeout(() => {
        timerId = null;
        rafId = window.requestAnimationFrame(() => {
          rafId = null;
          setWidth((prev) => (prev === nextWidth ? prev : nextWidth));
        });
      }, 120);
    });
    observer.observe(node);
    return () => {
      if (timerId !== null) window.clearTimeout(timerId);
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      observer.disconnect();
    };
  }, []);
  const index = Math.max(
    0,
    selected ? rows.findIndex(row => row.date === selected) : rows.length - 1
  );
  const maximum = Math.max(1, ...rows.map(row => row[metric]));
  const step = Math.max(1, 10 ** Math.floor(Math.log10(maximum)));
  const top = Math.ceil(maximum / step) * step;
  const left = 32,
    right = width - 12,
    bottom = 156,
    height = 136;
  const unit = (right - left) / rows.length;
  const x = (i: number) => left + (i + 0.5) * unit;
  const y = (value: number) => bottom - (value / top) * height;
  const line = rows.map((row, i) => `${i ? "L" : "M"}${x(i)},${y(row[metric])}`).join(" ");
  const ticks = [...new Set([0, Math.floor(top / 2), top])];
  const dates = [...new Set([0, Math.floor((rows.length - 1) / 2), rows.length - 1])];
  const active = rows[index];
  return (
    <div ref={container}>
      <div className="mb-1 flex min-h-6 items-center justify-between gap-2 text-xs">
        <span className="text-muted-foreground">{dateLabel(active.date)}</span>
        <span className="font-medium tabular-nums">
          {label}
          <span className="ml-2">{number(active[metric])}</span>
        </span>
      </div>
      <div
        tabIndex={0}
        role="group"
        aria-label={t("Daily chart. Use left and right arrows to inspect dates.")}
        className="rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-primary/40"
        onKeyDown={event => {
          if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
            event.preventDefault();
            setSelected(
              rows[
                Math.max(0, Math.min(rows.length - 1, index + (event.key === "ArrowLeft" ? -1 : 1)))
              ].date
            );
          }
        }}
      >
        <svg
          role="img"
          aria-labelledby={`${id}-title`}
          viewBox={`0 0 ${width} 184`}
          className="block h-[184px] w-full overflow-visible"
        >
          <title id={`${id}-title`}>
            {t("{{metric}} by day. Exact values are available in the daily data table.", {
              metric: label,
            })}
          </title>
          {ticks.map(value => (
            <g key={value}>
              <line
                x1={left}
                x2={right}
                y1={y(value)}
                y2={y(value)}
                stroke="currentColor"
                className="text-border"
                strokeDasharray={value ? "3 4" : undefined}
              />
              <text
                x={left - 9}
                y={y(value) + 4}
                textAnchor="end"
                fontSize="10"
                fill="currentColor"
                className="text-muted-foreground"
              >
                {value}
              </text>
            </g>
          ))}
          {style === "line" ? (
            <>
              <path
                d={`${line} L${x(rows.length - 1)},${bottom} L${x(0)},${bottom} Z`}
                fill={color}
                opacity="0.055"
              />
              <path
                d={line}
                fill="none"
                stroke={color}
                strokeWidth="2"
                strokeLinejoin="round"
                strokeLinecap="round"
              />
              {rows.length <= 7 &&
                rows.map((row, i) => (
                  <circle key={row.date} cx={x(i)} cy={y(row[metric])} r="2.5" fill={color} />
                ))}
            </>
          ) : (
            rows.map((row, i) => (
              <rect
                key={row.date}
                x={x(i) - unit * 0.32}
                y={y(row[metric])}
                width={Math.max(1, unit * 0.64)}
                height={bottom - y(row[metric])}
                rx={Math.min(2, unit / 5)}
                fill={color}
                opacity={index === i ? 1 : 0.68}
              />
            ))
          )}
          <line
            x1={x(index)}
            x2={x(index)}
            y1="16"
            y2={bottom}
            stroke={color}
            opacity="0.25"
            strokeDasharray="3 3"
          />
          <circle
            cx={x(index)}
            cy={y(active[metric])}
            r="3.5"
            fill={color}
            stroke="var(--card)"
            strokeWidth="2"
          />
          {dates.map(i => (
            <text
              key={i}
              x={i === 0 ? left : i === rows.length - 1 ? right : x(i)}
              y="178"
              textAnchor={i === 0 ? "start" : i === rows.length - 1 ? "end" : "middle"}
              fontSize="10"
              fill="currentColor"
              className="text-muted-foreground"
            >
              {dateLabel(rows[i].date)}
            </text>
          ))}
          {rows.map((row, i) => (
            <rect
              key={row.date}
              x={left + i * unit}
              y="0"
              width={unit}
              height={bottom}
              fill="transparent"
              onPointerMove={() => setSelected(row.date)}
              onClick={() => setSelected(row.date)}
            >
              <title>{`${row.date}: ${row[metric]}`}</title>
            </rect>
          ))}
        </svg>
      </div>
    </div>
  );
}
