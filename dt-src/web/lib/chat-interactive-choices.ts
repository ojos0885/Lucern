/**
 * Deterministic extractor for clickable options / verdicts / step-fault picks
 * inside free-form Markdown assistant turns (shared by PartnerChat & Home Chat).
 */

export interface InteractiveChoiceItem {
  key: string;
  label: string;
  text: string;
}

export interface InteractivePromptSpec {
  kind: 'options' | 'step_fault' | 'verdict';
  multiple: boolean;
  titleKey: string;
  items: InteractiveChoiceItem[];
}

function stripNonQuestionBlocks(raw: string): string {
  return String(raw || '')
    .replace(/```[\s\S]*?```/g, '\n')
    .replace(/\$\$[\s\S]*?\$\$/g, '\n')
    .replace(/<details[\s\S]*?<\/details>/gi, '\n')
    .replace(/<details[\s\S]*$/gi, '\n');
}

function cleanOptionText(raw: string): string {
  return raw
    .replace(/^\*{1,2}([^*]+)\*{1,2}$/, '$1')
    .replace(/\*{2}([^*]+)\*{2}/g, '$1')
    .replace(/\s+/g, ' ')
    .trim();
}

const LETTER_OPT_RE =
  /^\s*(?:[-*+]\s+)?(?:【|\(|\[)?(?:\*{1,2})?([A-Fa-f])(?:\*{1,2})?(?:\)|】|\])?\s*(?:[.)、:：]|\s{1,})(?:\*{1,2})?\s*(.+?)\s*$/;

const CIRCLED_DIGITS = ['①', '②', '③', '④', '⑤', '⑥'] as const;
const CIRCLED_OPT_RE = /^\s*(?:[-*+]\s+)?([①②③④⑤⑥])\s*[.)、:：]?\s*(.+?)\s*$/;

const NUMBERED_STEP_RE = /^\s*(\d+)\.\s+(.+?)\s*$/;

const MULTI_SELECT_RE = /(?:多选|不定项|选出所有|哪些|哪几个|which ones|select all|multiple choices|choose all)/i;
const STEP_FAULT_QUESTION_RE =
  /(?:哪一?步|第几步|哪处|哪个步骤|which step|where did (?:it|the derivation|this) go wrong|first (?:incorrect|invalid|wrong) step)/i;
const VERDICT_QUESTION_RE =
  /(?:判断(?:对错|题)?|成立吗|是否成立|对不对|正确吗|对吗|true or false|does this hold)\s*[？?:：]?\s*$/i;

function extractSequentialOptionRuns(
  lines: string[],
  regex: RegExp,
  expectedOrder: readonly string[],
): InteractiveChoiceItem[] | null {
  const runs: InteractiveChoiceItem[][] = [];
  let current: InteractiveChoiceItem[] = [];

  for (const line of lines) {
    const m = regex.exec(line);
    if (!m) {
      if (current.length >= 2) runs.push(current);
      if (line.trim() !== '') current = [];
      continue;
    }
    const rawKey = m[1].toUpperCase();
    const expected = expectedOrder[current.length];
    if (rawKey === expected) {
      current.push({
        key: rawKey,
        label: rawKey,
        text: cleanOptionText(m[2]),
      });
    } else if (rawKey === expectedOrder[0]) {
      if (current.length >= 2) runs.push(current);
      current = [
        {
          key: rawKey,
          label: rawKey,
          text: cleanOptionText(m[2]),
        },
      ];
    } else {
      if (current.length >= 2) runs.push(current);
      current = [];
    }
  }
  if (current.length >= 2) runs.push(current);
  if (runs.length === 0) return null;
  return runs[runs.length - 1];
}

export function extractInteractivePrompt(markdown: string): InteractivePromptSpec | null {
  const stripped = stripNonQuestionBlocks(markdown);
  const lines = stripped.split(/\r?\n/);

  // 1. Explicit A/B/C/D... options (e.g., "- A. 步骤 1..." or "B) ...")
  const alpha = extractSequentialOptionRuns(lines, LETTER_OPT_RE, ['A', 'B', 'C', 'D', 'E', 'F']);
  if (alpha && alpha.length >= 2) {
    return {
      kind: 'options',
      multiple: MULTI_SELECT_RE.test(stripped),
      titleKey: 'Quick pick answer',
      items: alpha,
    };
  }

  // 2. Explicit circled choices ① ② ③ ④
  const circled = extractSequentialOptionRuns(lines, CIRCLED_OPT_RE, CIRCLED_DIGITS);
  if (circled && circled.length >= 2) {
    return {
      kind: 'options',
      multiple: MULTI_SELECT_RE.test(stripped),
      titleKey: 'Quick pick answer',
      items: circled,
    };
  }

  // 3. Numbered steps paired with an explicit "which step is flawed?" question at the end
  const nonEmptyTail = lines.filter((l) => l.trim().length > 0).slice(-3).join(' ');
  if (STEP_FAULT_QUESTION_RE.test(nonEmptyTail)) {
    const steps: InteractiveChoiceItem[] = [];
    let expectedNum = 1;
    for (const line of lines) {
      const m = NUMBERED_STEP_RE.exec(line);
      if (m && Number(m[1]) === expectedNum && expectedNum <= 8) {
        steps.push({
          key: String(expectedNum),
          label: `#${expectedNum}`,
          text: cleanOptionText(m[2]).slice(0, 72),
        });
        expectedNum += 1;
      }
    }
    if (steps.length >= 2) {
      return {
        kind: 'step_fault',
        multiple: false,
        titleKey: 'Pick the faulty step',
        items: steps,
      };
    }
  }

  // 4. Explicit True / False / Sound-or-Flawed closing prompt
  if (VERDICT_QUESTION_RE.test(nonEmptyTail.trim())) {
    return {
      kind: 'verdict',
      multiple: false,
      titleKey: 'Quick judgment',
      items: [
        { key: 'valid', label: '✓', text: 'Valid / Correct' },
        { key: 'flawed', label: '✗', text: 'Flawed / Incorrect' },
      ],
    };
  }

  return null;
}

export function formatInteractiveReply(
  spec: InteractivePromptSpec,
  selectedKeys: string[],
  translate?: (key: string, options?: Record<string, string>) => string,
): string {
  const picked = spec.items.filter((item) => selectedKeys.includes(item.key));
  if (picked.length === 0) return '';
  const fmt = translate ?? ((k: string) => k);

  if (spec.kind === 'step_fault') {
    const nums = picked.map((p) => p.label.replace(/#/g, '')).join(', ');
    return fmt('I think the issue is in step {{steps}}.', { steps: nums });
  }
  if (spec.kind === 'verdict') {
    const item = picked[0];
    return item.key === 'valid'
      ? fmt('I think this statement holds (True).')
      : fmt('I think this statement is flawed (False).');
  }
  if (picked.length === 1) {
    const item = picked[0];
    return fmt('I choose {{choice}} ({{detail}})', {
      choice: item.label,
      detail: item.text,
    });
  }
  const labels = picked.map((p) => p.label).join(', ');
  return fmt('I choose {{choices}}', { choices: labels });
}
