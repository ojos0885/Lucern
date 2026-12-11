"use client";
import dynamic from "next/dynamic";
import type { InlineMathTextProps } from "./InlineMathText";

const LazyMath = dynamic(
  () => import("./InlineMathText").then((m) => m.InlineMathText),
  { ssr: false },
);
const RE = /(?<!\\)\$(?!\s)((?:\\.|[^$\\\n])+?)(?<!\s)\$/g;
const CUR = /^\s*(?:\d|USD|EUR|GBP|RMB|CNY|JPY|\$)/i;

function hasMath(s: string): boolean {
  if (!s) return false;
  if (/\$\$|\\\(|\\\[|\\begin\{/.test(s)) return true;
  RE.lastIndex = 0;
  for (let m: RegExpExecArray | null; (m = RE.exec(s)); ) {
    const t = m[1].trim();
    if (t && (/[\\^_=<>+\-*/{}()[\]]/.test(t) || !CUR.test(t))) return true;
  }
  return false;
}

export function DeferredInlineMathText(p: InlineMathTextProps) {
  return hasMath(p.text) ? (
    <LazyMath {...p} />
  ) : (
    <span className={p.className || undefined}>{p.text}</span>
  );
}
