import type { StreamEvent } from "@/features/chat/model/protocol";

export interface CodeVerificationRun {
  id: string;
  toolName: string;
  language: string;
  code: string;
  output: string;
  usesSymbolic: boolean;
}

export interface CodeVerificationSummary {
  verifiedCount: number;
  usesSymbolic: boolean;
  runs: CodeVerificationRun[];
}

const SHELL_LANGUAGES = new Set([
  "shell",
  "sh",
  "bash",
  "zsh",
  "powershell",
  "pwsh",
  "cmd",
  "bat",
]);

const VERIFIER_TOOL_NAMES = new Set([
  "exec",
  "python_exec",
  "run_python",
  "sympy",
  "verify_math",
  "math_verify",
]);

const SYMBOLIC_ENGINE_RE =
  /\b(?:import\s+sympy|from\s+sympy\b|sympy\.|sp\.(?:Symbol|symbols|solve|integrate|diff|limit|Matrix|simplify|Eq|Rational))\b/i;

const ARTIFACT_BOILERPLATE_RE =
  /\n*No new or changed artifacts were produced by this call\.\s*$/i;
const TRAILING_EXIT_ZERO_RE = /\n*Exit code:\s*0\s*$/i;
const NONZERO_EXIT_RE = /\bExit code:\s*([1-9]\d*|-\d+)\b/i;

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function readToolName(event: StreamEvent): string {
  const meta = asRecord(event.metadata);
  const explicit =
    (typeof meta.tool === "string" && meta.tool.trim()) ||
    (typeof meta.tool_name === "string" && meta.tool_name.trim()) ||
    "";
  if (explicit) return explicit.toLowerCase();
  if (event.type === "tool_call" && typeof event.content === "string") {
    return event.content.trim().toLowerCase();
  }
  return "";
}

function isDeterministicCodeCall(
  toolName: string,
  args: Record<string, unknown>,
): boolean {
  if (!VERIFIER_TOOL_NAMES.has(toolName)) return false;
  const rawLang =
    typeof args.language === "string" ? args.language.trim().toLowerCase() : "";
  if (rawLang && SHELL_LANGUAGES.has(rawLang)) return false;
  return true;
}

function isResultVerified(result: StreamEvent): boolean {
  const meta = asRecord(result.metadata);
  if (meta.call_state === "error") return false;

  const toolMeta = asRecord(meta.tool_metadata);
  if (toolMeta.timed_out === true) return false;
  if (toolMeta.success === false) return false;
  if (
    typeof toolMeta.sandbox_error === "string" &&
    toolMeta.sandbox_error.trim().length > 0
  ) {
    return false;
  }
  if (typeof toolMeta.exit_code === "number") {
    return toolMeta.exit_code === 0;
  }

  const content = String(result.content ?? "").trim();
  if (!content) return true;
  if (
    content.startsWith("Error executing ") ||
    content.startsWith("Error: ") ||
    content.includes("Traceback (most recent call last):") ||
    content.includes("(command timed out)") ||
    NONZERO_EXIT_RE.test(content) ||
    /^\[error\]/i.test(content)
  ) {
    return false;
  }
  return true;
}

function cleanSnippet(raw: string, maxChars: number): string {
  const cleaned = String(raw || "")
    .replace(ARTIFACT_BOILERPLATE_RE, "")
    .replace(TRAILING_EXIT_ZERO_RE, "")
    .trim();
  if (cleaned.length <= maxChars) return cleaned;
  return `${cleaned.slice(0, maxChars - 1).trimEnd()}…`;
}

/**
 * Inspect a turn's real streamed/persisted `tool_call` + `tool_result` events
 * and return a deterministic verification summary ONLY when local Python or
 * symbolic math code actually executed cleanly (exit_code === 0, not timed out,
 * no sandbox error, and the final code execution attempt in the turn succeeded).
 */
export function extractCodeVerification(
  events: readonly StreamEvent[] | undefined,
): CodeVerificationSummary | null {
  if (!events || events.length === 0) return null;

  type PendingCall = {
    id: string;
    callId: string;
    toolName: string;
    language: string;
    code: string;
    result: StreamEvent | null;
  };

  const tracked: PendingCall[] = [];
  const openByCallId = new Map<string, PendingCall>();
  const ignoredCallIds = new Set<string>();
  let pendingIgnoredExecCount = 0;

  for (let idx = 0; idx < events.length; idx += 1) {
    const event = events[idx];
    if (event.type === "tool_call") {
      const meta = asRecord(event.metadata);
      const args = asRecord(meta.args);
      const toolName = readToolName(event);
      const callId = typeof meta.call_id === "string" ? meta.call_id.trim() : "";
      if (!isDeterministicCodeCall(toolName, args)) {
        if (VERIFIER_TOOL_NAMES.has(toolName)) {
          if (callId) ignoredCallIds.add(callId);
          else pendingIgnoredExecCount += 1;
        }
        continue;
      }
      const language =
        typeof args.language === "string" && args.language.trim()
          ? args.language.trim()
          : "python";
      const code =
        typeof args.code === "string"
          ? args.code
          : typeof args.expression === "string"
            ? args.expression
            : "";
      const entry: PendingCall = {
        id: callId || `code-run-${idx}`,
        callId,
        toolName,
        language,
        code: cleanSnippet(code, 900),
        result: null,
      };
      tracked.push(entry);
      if (callId) openByCallId.set(callId, entry);
      continue;
    }

    if (event.type === "tool_result") {
      const meta = asRecord(event.metadata);
      const callId = typeof meta.call_id === "string" ? meta.call_id.trim() : "";
      const toolName = readToolName(event);

      if (callId && ignoredCallIds.has(callId)) {
        ignoredCallIds.delete(callId);
        continue;
      }

      let matched: PendingCall | undefined;
      if (callId && openByCallId.has(callId)) {
        matched = openByCallId.get(callId);
        openByCallId.delete(callId);
      } else if (VERIFIER_TOOL_NAMES.has(toolName)) {
        if (!callId && pendingIgnoredExecCount > 0) {
          pendingIgnoredExecCount -= 1;
          continue;
        }
        for (let j = tracked.length - 1; j >= 0; j -= 1) {
          if (!tracked[j].result && tracked[j].toolName === toolName) {
            matched = tracked[j];
            break;
          }
        }
        // Handle persisted/resumed turns where only tool_result survived.
        // For generic `exec`, never assume Python without a paired tool_call or
        // explicit non-shell language metadata (avoids false positives if a
        // shell `tool_call` was evicted by preview compaction).
        if (!matched) {
          const toolMeta = asRecord(meta.tool_metadata);
          const explicitLang =
            typeof toolMeta.language === "string"
              ? toolMeta.language.trim().toLowerCase()
              : "";
          const safeStandalone =
            toolName !== "exec" ||
            (Boolean(explicitLang) && !SHELL_LANGUAGES.has(explicitLang));
          if (!safeStandalone) continue;
          const standalone: PendingCall = {
            id: callId || `code-result-${idx}`,
            callId,
            toolName,
            language: explicitLang || "python",
            code: "",
            result: event,
          };
          tracked.push(standalone);
          continue;
        }
      }

      if (matched) {
        matched.result = event;
      }
    }
  }

  if (tracked.length === 0) return null;

  const evaluated = tracked
    .filter((entry) => entry.result !== null)
    .map((entry) => {
      const verified = isResultVerified(entry.result as StreamEvent);
      const output = cleanSnippet(String(entry.result?.content ?? ""), 600);
      const usesSymbolic =
        entry.toolName === "sympy" || SYMBOLIC_ENGINE_RE.test(entry.code);
      return {
        verified,
        run: {
          id: entry.id,
          toolName: entry.toolName,
          language: entry.language,
          code: entry.code,
          output,
          usesSymbolic,
        } satisfies CodeVerificationRun,
      };
    });

  if (evaluated.length === 0) return null;
  // Never badge a turn as verified if its latest code execution attempt failed.
  if (!evaluated[evaluated.length - 1].verified) return null;

  const verifiedRuns = evaluated
    .filter((item) => item.verified)
    .map((item) => item.run);

  if (verifiedRuns.length === 0) return null;

  return {
    verifiedCount: verifiedRuns.length,
    usesSymbolic: verifiedRuns.some((run) => run.usesSymbolic),
    runs: verifiedRuns,
  };
}
