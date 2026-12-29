import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { expect, it } from "vitest";

const root = path.resolve("components/reading");
const readers = readdirSync(root, { recursive: true, encoding: "utf8" })
  .filter((file) => /\.tsx?$/.test(file))
  .map((file) => [file, readFileSync(path.join(root, file), "utf8")] as const);

it("leaves the main landmark to the shell in every reader surface", () => {
  expect(readers.some(([, code]) => code.includes("data-reading-workspace"))).toBe(true);
  expect(readers.filter(([, code]) => /<main\b|role=["']main["']/.test(code)).map(([file]) => file)).toEqual([]);
});

it("defers reading layout writes out of ResizeObserver delivery", () => {
  const composer = "hooks/useMeasuredHeight.ts";
  const watched = [...readers, [composer, readFileSync(composer, "utf8")] as const];
  const observers = watched.filter(([, code]) => /\bnew ResizeObserver\(/.test(code));
  expect(observers.length).toBeGreaterThan(0);
  for (const [file, code] of observers) {
    // PDF and the embedded browser merge other events with resize in their own frame.
    for (const call of code.matchAll(/new ResizeObserver\(([^;]+)/g)) {
      expect(call[1], file).toMatch(/^(?:schedule(?:Measure)?\)|bounds\)|\(\) => \{\s*if \(frame === null\) frame = requestAnimationFrame\()/);
    }
    expect(code, file).toMatch(/requestAnimationFrame\(/);
    expect(code, file).toMatch(/cancelAnimationFrame\(/);
  }
});
