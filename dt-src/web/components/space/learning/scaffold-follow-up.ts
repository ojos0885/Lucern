import type {
  StepScaffoldSessionResponse,
  StepScaffoldStepView,
  StepSubmitRequest,
} from "@/lib/learning-api";

export function activeScaffoldStep(
  card: StepScaffoldSessionResponse,
): StepScaffoldStepView | undefined {
  const index = card.current_step_index;
  const pending = card.steps.filter((step) => !step.completed);
  const indexed = card.steps[index];
  if (pending.length) {
    return pending.find((step) => step.step_index === index + 1)
      ?? (indexed && !indexed.completed ? indexed : pending[0]);
  }
  return card.completed
    ? card.steps.at(-1)
    : card.steps[Math.min(card.steps.length - 1, Math.max(0, index))];
}

// Only data visible in the current exercise. Worked answers, other variants,
// unsubmitted drafts and locked steps never belong to the tutor request.
export function scaffoldFollowup(
  card: StepScaffoldSessionResponse | null,
  pathId: string,
  kcId: string,
  language: "zh" | "en",
  mistake: Pick<StepSubmitRequest, "session_id" | "step_id" | "answer"> | null,
) {
  if (!card || card.path_id !== pathId || card.atlas_kc_id !== kcId) return;
  const step = activeScaffoldStep(card);
  if (!step) return;
  const zh = language === "zh";
  const stem = zh ? card.stem_zh : card.stem_en || card.stem_zh;
  const prompt = zh ? step.prompt_zh : step.prompt_en || step.prompt_zh;
  const attempt = mistake?.session_id === card.session_id && mistake.step_id === step.step_id
    ? mistake.answer?.trim()
    : undefined;
  const choices = Array.isArray(step.options)
    ? step.options.map((opt, i) => `${String.fromCharCode(65 + i)}. ${opt}`)
    : Object.entries(step.options || {}).map(([key, value]) => `${key}. ${value}`);
  return {
    question_type: "step_scaffold",
    question_id: card.problem_id,
    atlas_kc_id: card.atlas_kc_id,
    step_id: step.step_id,
    question: [stem, zh ? `第 ${step.step_index} 步：${prompt}` : `Step ${step.step_index}: ${prompt}`, ...choices]
      .filter(Boolean).join("\n"),
    ...(attempt ? { user_answer: attempt, is_correct: false } : {}),
  };
}

export type ScaffoldFollowup = ReturnType<typeof scaffoldFollowup>;
