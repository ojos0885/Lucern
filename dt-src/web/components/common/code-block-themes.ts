/// <reference path="./react-syntax-highlighter-prism-themes.d.ts" />

import type { CSSProperties } from "react";
import type { CodeBlockThemeId } from "../../lib/code-block-theme-id";

export { CODE_BLOCK_THEME_OPTIONS, DEFAULT_CODE_BLOCK_THEME_ID, type CodeBlockThemeId } from "../../lib/code-block-theme-id";

export type PrismTheme = Record<string, CSSProperties>;
type PrismThemeId = Exclude<CodeBlockThemeId, "lucernAuto">;

// Literal paths let the bundler make one asynchronous chunk per saved theme.
const loaders: Record<PrismThemeId, () => Promise<{ default: PrismTheme }>> = {
  a11yDark: () => import("react-syntax-highlighter/dist/esm/styles/prism/a11y-dark"),
  a11yOneLight: () => import("react-syntax-highlighter/dist/esm/styles/prism/a11y-one-light"),
  atomDark: () => import("react-syntax-highlighter/dist/esm/styles/prism/atom-dark"),
  base16AteliersulphurpoolLight: () => import("react-syntax-highlighter/dist/esm/styles/prism/base16-ateliersulphurpool.light"),
  cb: () => import("react-syntax-highlighter/dist/esm/styles/prism/cb"),
  coldarkCold: () => import("react-syntax-highlighter/dist/esm/styles/prism/coldark-cold"),
  coldarkDark: () => import("react-syntax-highlighter/dist/esm/styles/prism/coldark-dark"),
  coyWithoutShadows: () => import("react-syntax-highlighter/dist/esm/styles/prism/coy-without-shadows"),
  coy: () => import("react-syntax-highlighter/dist/esm/styles/prism/coy"),
  darcula: () => import("react-syntax-highlighter/dist/esm/styles/prism/darcula"),
  dark: () => import("react-syntax-highlighter/dist/esm/styles/prism/dark"),
  dracula: () => import("react-syntax-highlighter/dist/esm/styles/prism/dracula"),
  duotoneDark: () => import("react-syntax-highlighter/dist/esm/styles/prism/duotone-dark"),
  duotoneEarth: () => import("react-syntax-highlighter/dist/esm/styles/prism/duotone-earth"),
  duotoneForest: () => import("react-syntax-highlighter/dist/esm/styles/prism/duotone-forest"),
  duotoneLight: () => import("react-syntax-highlighter/dist/esm/styles/prism/duotone-light"),
  duotoneSea: () => import("react-syntax-highlighter/dist/esm/styles/prism/duotone-sea"),
  duotoneSpace: () => import("react-syntax-highlighter/dist/esm/styles/prism/duotone-space"),
  funky: () => import("react-syntax-highlighter/dist/esm/styles/prism/funky"),
  ghcolors: () => import("react-syntax-highlighter/dist/esm/styles/prism/ghcolors"),
  gruvboxDark: () => import("react-syntax-highlighter/dist/esm/styles/prism/gruvbox-dark"),
  gruvboxLight: () => import("react-syntax-highlighter/dist/esm/styles/prism/gruvbox-light"),
  holiTheme: () => import("react-syntax-highlighter/dist/esm/styles/prism/holi-theme"),
  hopscotch: () => import("react-syntax-highlighter/dist/esm/styles/prism/hopscotch"),
  lucario: () => import("react-syntax-highlighter/dist/esm/styles/prism/lucario"),
  materialDark: () => import("react-syntax-highlighter/dist/esm/styles/prism/material-dark"),
  materialLight: () => import("react-syntax-highlighter/dist/esm/styles/prism/material-light"),
  materialOceanic: () => import("react-syntax-highlighter/dist/esm/styles/prism/material-oceanic"),
  nightOwl: () => import("react-syntax-highlighter/dist/esm/styles/prism/night-owl"),
  nord: () => import("react-syntax-highlighter/dist/esm/styles/prism/nord"),
  okaidia: () => import("react-syntax-highlighter/dist/esm/styles/prism/okaidia"),
  oneDark: () => import("react-syntax-highlighter/dist/esm/styles/prism/one-dark"),
  oneLight: () => import("react-syntax-highlighter/dist/esm/styles/prism/one-light"),
  pojoaque: () => import("react-syntax-highlighter/dist/esm/styles/prism/pojoaque"),
  prism: () => import("react-syntax-highlighter/dist/esm/styles/prism/prism"),
  shadesOfPurple: () => import("react-syntax-highlighter/dist/esm/styles/prism/shades-of-purple"),
  solarizedDarkAtom: () => import("react-syntax-highlighter/dist/esm/styles/prism/solarized-dark-atom"),
  solarizedlight: () => import("react-syntax-highlighter/dist/esm/styles/prism/solarizedlight"),
  synthwave84: () => import("react-syntax-highlighter/dist/esm/styles/prism/synthwave84"),
  tomorrow: () => import("react-syntax-highlighter/dist/esm/styles/prism/tomorrow"),
  twilight: () => import("react-syntax-highlighter/dist/esm/styles/prism/twilight"),
  vsDark: () => import("react-syntax-highlighter/dist/esm/styles/prism/vs-dark"),
  vs: () => import("react-syntax-highlighter/dist/esm/styles/prism/vs"),
  vscDarkPlus: () => import("react-syntax-highlighter/dist/esm/styles/prism/vsc-dark-plus"),
  xonokai: () => import("react-syntax-highlighter/dist/esm/styles/prism/xonokai"),
  zTouch: () => import("react-syntax-highlighter/dist/esm/styles/prism/z-touch"),
};

const keyword = { color: "var(--dt-code-keyword)" };
const string = { color: "var(--dt-code-string)" };
const comment = { color: "var(--dt-code-comment)" };
const constant = { color: "var(--dt-code-constant)" };
const base = { color: "var(--dt-code-ink)", backgroundColor: "var(--dt-code-paper)" };

// CSS changes the palette at paint time, including when the system theme switches.
export const lucernAuto: PrismTheme = {
  'pre[class*="language-"]': base,
  'code[class*="language-"]': base,
  keyword, operator: keyword, atrule: keyword, tag: keyword,
  string, char: string, regex: string, "attr-value": string,
  comment, prolog: comment, doctype: comment, cdata: comment,
  number: constant, constant, boolean: constant, symbol: constant,
  builtin: constant, function: keyword, "class-name": keyword,
};

export async function getCodeBlockTheme(id: string): Promise<PrismTheme> {
  if (!Object.hasOwn(loaders, id)) return lucernAuto;
  return (await loaders[id as PrismThemeId]()).default;
}

// Prism's published presets use both single- and double-quoted selectors.
function baseStyle(style: PrismTheme, tag: "pre" | "code") {
  return style[`${tag}[class*="language-"]`] ?? style[`${tag}[class*='language-']`];
}

export function getCodeBlockThemeBackground(style: PrismTheme): string | undefined {
  const pre = baseStyle(style, "pre");
  const background = pre?.backgroundColor ?? pre?.background;
  return typeof background === "string" ? background : undefined;
}

export function getCodeBlockThemeForeground(style: PrismTheme): string | undefined {
  return baseStyle(style, "code")?.color ?? baseStyle(style, "pre")?.color;
}
