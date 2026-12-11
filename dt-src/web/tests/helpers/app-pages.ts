import { existsSync, readdirSync, statSync } from "node:fs";
import path from "node:path";

const ROOT = process.cwd();
const APP_ROOT = path.join(ROOT, "app");

function walk(directory: string): string[] {
  return readdirSync(directory).flatMap((name) => {
    const absolute = path.join(directory, name);
    return statSync(absolute).isDirectory() ? walk(absolute) : [absolute];
  });
}

function pagePattern(pageFile: string): RegExp {
  const relative = path.relative(APP_ROOT, path.dirname(pageFile));
  const segments = relative
    .split(path.sep)
    .filter((segment) => segment && !/^\(.+\)$/.test(segment) && !segment.startsWith("@"));
  let expression = "";
  for (const segment of segments) {
    if (/^\[\[\.\.\..+\]\]$/.test(segment)) {
      expression += "(?:/.+)?";
    } else if (/^\[\.\.\..+\]$/.test(segment)) {
      expression += "/.+";
    } else if (/^\[.+\]$/.test(segment)) {
      expression += "/[^/]+";
    } else {
      expression += `/${segment.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}`;
    }
  }
  return new RegExp(`^${expression || "/"}/?$`);
}

const pagePatterns = walk(APP_ROOT)
  .filter((file) => /^page\.(?:ts|tsx|js|jsx)$/.test(path.basename(file)))
  .map(pagePattern);

export function isPagePath(value: string): boolean {
  const pathname = value.split(/[?#]/, 1)[0] || "/";
  return pagePatterns.some((pattern) => pattern.test(pathname));
}

export function isPublicDocument(value: string): boolean {
  const pathname = value.split(/[?#]/, 1)[0];
  if (!/\.(?:txt|pdf|md)$/i.test(pathname)) return false;
  const root = path.resolve(ROOT, "public");
  const absolute = path.resolve(root, `.${pathname}`);
  return !path.relative(root, absolute).startsWith("..") && existsSync(absolute) && statSync(absolute).isFile();
}
