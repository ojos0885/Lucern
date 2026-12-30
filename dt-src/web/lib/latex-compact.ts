// JSON can turn a control word's first two characters into a single byte.
// Only restore a known suffix with a valid boundary or operand.
const DECODED_PREFIX: Record<string, string> = { "\f": "f", "\t": "t", "\b": "b", "\r": "r" };
const DECODED_COMMAND =
  /(?:\frac|\tfrac)(?=[ \t]*[{\d])|\x08(?:eta(?![a-zA-Z])|(?:oxed|egin|ar)(?=[ \t]*\{))|\t(?:imes(?![a-zA-Z])|heta(?![a-zA-Z])|ext(?=[ \t]*\{))|\r(?:ightarrow(?![a-zA-Z])|ight(?=[ \t]*[)\]}|.\\]))/g;
const JOINED_PRODUCT =
  /(?<=[0-9})])(\\times|\\cdot|\times)(?:(sqrt(?=\d)|[dt]?frac(?=\d\d))|(?=[xyznt](?![A-Za-z])))/g;
const SHORT_COMMAND =
  /(?<![a-zA-Z0-9_\\])(?:[dt]?frac(?=\d{2}(?![a-zA-Z0-9_]))|sqrt(?=\d(?![a-zA-Z0-9_])))/g;
const SHORT_FRACTION =
  /(?<!\\)(\\[dt]?frac)(?![a-zA-Z])[ \t]*(\{[^{}$\n]*\}|[0-9a-zA-Z])[ \t]*(\{[^{}$\n]*\}|[0-9a-zA-Z])/g;

function expandMathTokens(text: string): string {
  return text
    .replace(JOINED_PRODUCT, (_, op: string, command?: string) =>
      (op === "\times" ? "\\times" : op) + (command ? "\\" + command : " "),
    )
    .replace(SHORT_COMMAND, "\\$&")
    .replace(SHORT_FRACTION, (match, name: string, top: string, bottom: string) => {
      if (top.startsWith("{") && bottom.startsWith("{")) return match;
      return name + [top, bottom].map((v) => (v.startsWith("{") ? v : "{" + v + "}")).join("");
    })
    .replace(/(?<!\\)(\\sqrt(?:\[\d+\])?)[ \t]*(\d)/g, "$1{$2}");
}

/** Repair compact TeX tokens outside code, URLs, and textual command arguments. */
export function repairCompactLatex(source: string): string {
  if (!/[\t\f\x08\r]|frac|sqrt|\\(?:times|cdot)/.test(source)) return source;
  const text = source.replace(DECODED_COMMAND, (cmd) => "\\" + DECODED_PREFIX[cmd[0]] + cmd.slice(1));
  const literal =
    /https?:\/\/[^\s<>]+|\]\([^\n)]*\)|\\(?:text(?:sf|tt|bf|it|rm|normal)?|operatorname|mbox)\s*\{/g;
  let cursor = 0;
  let out = "";
  for (let match; (match = literal.exec(text)); ) {
    out += expandMathTokens(text.slice(cursor, match.index));
    cursor = literal.lastIndex;
    if (match[0].startsWith("\\")) {
      let depth = 1;
      while (depth && cursor < text.length) {
        const ch = text[cursor++];
        if (ch === "\\") cursor++;
        else if (ch === "{") depth++;
        else if (ch === "}") depth--;
      }
      literal.lastIndex = cursor;
    }
    out += text.slice(match.index, cursor);
  }
  return out + expandMathTokens(text.slice(cursor));
}
