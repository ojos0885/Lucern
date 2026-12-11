/** Normalize a version string into a ``vMAJOR.MINOR.PATCH`` tag form.
 *
 * Accepts PEP 440 / semver forms used in ``deeptutor/__version__.py`` and
 * GitHub release tags (``1.4.0``, ``v1.4.0``, ``1.4.0rc1``, ``v1.0.0-beta.4``)
 * while rejecting git-describe output like ``v1.2.3-5-gabc1234``.
 */
export function normalizeVersionTag(
  raw: string | null | undefined,
): string | null {
  const value = raw?.trim();
  if (!value) return null;
  const match = value.match(
    /^v?(\d+\.\d+(?:\.\d+)?(?:(?:rc|a|b)\d+|\.dev\d+|\.post\d+|-[A-Za-z][0-9A-Za-z.-]*)?)$/,
  );
  return match ? `v${match[1]}` : null;
}

/** Client names, matching ``edition()`` in apps/desktop/src/platform.mjs.
 *
 * ``full`` (start screen, Settings): ``Open DeepTutor for MacOS with Apple Silicon``.
 * ``short`` where space is tight: ``MacOS (Apple Silicon)``.
 */
export interface ClientEdition {
  full: string;
  short: string;
}

const WEB: ClientEdition = { full: "Lucern Web", short: "Web" };
const EDITIONS: Record<string, ClientEdition> = {
  "macOS; arm64": {
    full: "Lucern for MacOS with Apple Silicon",
    short: "MacOS (Apple Silicon)",
  },
  "macOS; x64": {
    full: "Lucern for MacOS with Intel Silicon",
    short: "MacOS (Intel)",
  },
  "Windows; x64": { full: "Lucern for Windows", short: "Windows" },
  // Shells from 1.7.0 sent no architecture.
  macOS: { full: "Lucern for MacOS", short: "MacOS" },
  Windows: { full: "Lucern for Windows", short: "Windows" },
};

/** The desktop shell appends ``Lucern/<version> (macOS; arm64)`` (or legacy TARN/OpenDeepTutor) to its user agent. */
const DESKTOP_AGENT = /\b(?:OpenDeepTutor|TARN|Lucern)\/\S+ \(([^)]+)\)/;

/** The client this page runs in: a desktop edition, or the web UI in a browser. */
export function clientEdition(userAgent?: string | null): ClientEdition {
  const agent =
    userAgent ?? (typeof navigator === "undefined" ? "" : navigator.userAgent);
  const platform = DESKTOP_AGENT.exec(agent)?.[1];
  return (platform && EDITIONS[platform]) || WEB;
}

/** ``Lucern v1.0`` — concise product version label for menus and About hero headings. */
export function brandVersionLabel(version: string | null | undefined): string {
  const tag = normalizeVersionTag(version);
  return tag ? `Lucern ${tag}` : "Lucern";
}

/** ``Lucern for Windows v1.0`` / ``Lucern Web v1.0``. */
export function clientEditionLabel(
  version: string | null | undefined,
  userAgent?: string | null,
  form: keyof ClientEdition = "full",
): string {
  const tag = normalizeVersionTag(version);
  return [clientEdition(userAgent)[form], tag].filter(Boolean).join(" ");
}
