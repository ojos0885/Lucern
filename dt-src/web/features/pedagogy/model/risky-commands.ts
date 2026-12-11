const SHELL_OR_SQL_LANGS = new Set([
  "bash",
  "sh",
  "zsh",
  "shell",
  "powershell",
  "pwsh",
  "ps1",
  "cmd",
  "bat",
  "sql",
]);

export interface RiskyCommandMatch {
  reasonKey: string;
  pattern: string;
}

const RISKY_PATTERNS: ReadonlyArray<{ pattern: RegExp; reasonKey: string; label: string }> = [
  { pattern: /(?:^|\s)rm\s+-[a-zA-Z]*[rf][a-zA-Z]*\s+(?:\/|~|\*|\.\.)/m, reasonKey: "pedagogy.riskyCommand.deleteRecursive", label: "rm -rf" },
  { pattern: /(?:^|\s)rm\s+-(?:rf|fr)\b/m, reasonKey: "pedagogy.riskyCommand.deleteRecursive", label: "rm -rf" },
  { pattern: /\bmkfs(?:\.[a-z0-9]+)?\b/i, reasonKey: "pedagogy.riskyCommand.formatDisk", label: "mkfs" },
  { pattern: /\bdd\s+if=/i, reasonKey: "pedagogy.riskyCommand.rawDiskWrite", label: "dd if=" },
  { pattern: /\bchmod\s+-R\s+777\b/i, reasonKey: "pedagogy.riskyCommand.openPerms", label: "chmod -R 777" },
  { pattern: /\b(?:curl|wget)\b[^\n|]*\|\s*(?:sudo\s+)?(?:ba)?sh\b/i, reasonKey: "pedagogy.riskyCommand.pipeShell", label: "curl | sh" },
  { pattern: /\bDROP\s+(?:TABLE|DATABASE|SCHEMA)\b/i, reasonKey: "pedagogy.riskyCommand.sqlDrop", label: "DROP" },
  { pattern: /\bTRUNCATE\s+(?:TABLE\s+)?[A-Za-z_]/i, reasonKey: "pedagogy.riskyCommand.sqlTruncate", label: "TRUNCATE" },
  { pattern: /\bDELETE\s+FROM\s+[A-Za-z0-9_."`\[\]]+\s*(?:;|$)/im, reasonKey: "pedagogy.riskyCommand.sqlDeleteNoWhere", label: "DELETE without WHERE" },
  { pattern: /\bRemove-Item\b[^\n]*-Recurse[^\n]*-Force|\bRemove-Item\b[^\n]*-Force[^\n]*-Recurse/i, reasonKey: "pedagogy.riskyCommand.deleteRecursive", label: "Remove-Item -Recurse -Force" },
  { pattern: /\bFormat-Volume\b/i, reasonKey: "pedagogy.riskyCommand.formatDisk", label: "Format-Volume" },
  { pattern: /\bgit\s+reset\s+--hard\b|\bgit\s+push\s+(?:-f|--force)\b/i, reasonKey: "pedagogy.riskyCommand.gitForce", label: "git destructive" },
  { pattern: /\b(?:iptables|ufw)\b/i, reasonKey: "pedagogy.riskyCommand.firewallRule", label: "iptables/ufw" },
  { pattern: /\bsudo\s+/i, reasonKey: "pedagogy.riskyCommand.privilegedExec", label: "sudo" },
];

export function detectRiskyCommand(lang: string, code: string): RiskyCommandMatch | null {
  const normalizedLang = (lang || "").trim().toLowerCase();
  if (!SHELL_OR_SQL_LANGS.has(normalizedLang)) return null;
  const source = (code || "").trim();
  if (!source) return null;
  for (const rule of RISKY_PATTERNS) {
    if (rule.pattern.test(source)) {
      return { reasonKey: rule.reasonKey, pattern: rule.label };
    }
  }
  return null;
}
