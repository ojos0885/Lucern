/**
 * Transform prose and fenced blocks separately, including a streaming block
 * that hasn't closed yet. A shorter run, a different marker or a line with
 * an info string inside a fence is part of the example.
 */
export function mapMarkdownProse(
  content: string,
  prose: (value: string) => string,
  code: (value: string) => string = (value) => value,
): string {
  if (!content.includes("```") && !content.includes("~~~")) return prose(content);

  const lines = content.split("\n");
  const result: string[] = [];
  let start = 0;
  let fence = "";
  for (let i = 0; i < lines.length; i++) {
    const match = /^ {0,3}(`{3,}|~{3,})([^\n]*)$/.exec(lines[i]);
    if (!match) continue;
    const [, marker, info] = match;
    if (fence) {
      if (marker.startsWith(fence) && !info.trim()) {
        result.push(code(lines.slice(start, i + 1).join("\n")));
        start = i + 1;
        fence = "";
      }
    } else if (marker[0] !== "`" || !info.includes("`")) {
      if (i > start) result.push(prose(lines.slice(start, i).join("\n")));
      start = i;
      fence = marker;
    }
  }
  if (start < lines.length) {
    result.push((fence ? code : prose)(lines.slice(start).join("\n")));
  }
  return result.join("\n");
}

// A display span takes precedence over inline spans. Consume touching
// inline equations together without letting the second dollar of an
// unfinished display fence open an inline span. Escaped dollars are TeX.
export const DOLLAR_MATH_SPAN_RE =
  /(?<!\\)\$\$[\s\S]*?\$\$|(?<!\\)(?<!(?<!\\)\$)(?:\$(?!\s|\$)(?:\\.|[^\\$\n])+?(?<!\s)\$)+/g;

/**
 * Locate display fences without counting the join in $x$$y$ or dollars
 * in code. Preserve offsets so callers still slice the original Markdown.
 */
export function displayFenceLine(line: string): string {
  if (!line.includes("$$")) return line;
  const prose = line.replace(
    /(?<!`)(`+)(?!`)(?:(?!\1)[^\n])+?\1(?!`)/g,
    (code) => " ".repeat(code.length),
  );
  const tokens = /\\\$|\$\$|\$(?!\s|\$)(?:\\.|[^\\$\n])+?(?<!\s)\$/g;
  let cursor = 0;
  let out = "";
  let match: RegExpExecArray | null;
  while ((match = tokens.exec(prose))) {
    const span = match[0];
    if (span === "$$") continue;
    // A price gap ends with the next opener. Reconsider that dollar.
    if (
      /^\$\d/.test(span) &&
      (/[，。；：]|[-+=:]\$$|\d\s+[a-zA-Z]{2,}\s/.test(span) || /\d/.test(prose[tokens.lastIndex] ?? ""))
    ) {
      tokens.lastIndex--;
      continue;
    }
    out += prose.slice(cursor, match.index) + " ".repeat(span.length);
    cursor = tokens.lastIndex;
  }
  return out + prose.slice(cursor);
}
