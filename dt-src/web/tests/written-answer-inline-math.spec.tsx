import { useRef, useState } from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WrittenAnswer } from "@/components/learning/practice/session/WrittenAnswer";
import { MathTextareaBar } from "@/components/common/math/MathTextareaAssist";

vi.mock("react-i18next", () => {
  const t = (key: string, opts?: { defaultValue?: string }) =>
    opts?.defaultValue ?? key;
  return { useTranslation: () => ({ t }) };
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function WrittenAnswerHarness({
  initial = "",
  revealed = false,
}: {
  initial?: string;
  revealed?: boolean;
}) {
  const [answer, setAnswer] = useState(initial);
  const answerInputRef = useRef<HTMLTextAreaElement | null>(null);
  const handwrittenFileRef = useRef<HTMLInputElement | null>(null);
  const [handwrittenImg, setHandwrittenImg] = useState<{ name: string; dataUrl: string } | null>(null);
  const [handwrittenPages, setHandwrittenPages] = useState<Array<{ name: string; dataUrl: string }>>([]);

  return (
    <WrittenAnswer
      answer={answer}
      answerInputRef={answerInputRef}
      attachHandwrittenFile={vi.fn(async () => {})}
      busy={false}
      changeAnswer={setAnswer}
      error=""
      handleAnswerPaste={vi.fn()}
      handwrittenFileRef={handwrittenFileRef}
      handwrittenImg={handwrittenImg}
      handwrittenPages={handwrittenPages}
      imageOcclusion={null}
      insertSymbol={(sym) => setAnswer((prev) => prev + sym)}
      pocket={{ open: false, setOpen: vi.fn(), setListening: vi.fn(), register: vi.fn(() => () => {}) } as never}
      revealed={revealed}
      setHandwrittenImg={setHandwrittenImg}
      setHandwrittenPages={setHandwrittenPages}
      setPocketListening={vi.fn()}
      setPocketOpen={vi.fn()}
      t={((key: string, opts?: { defaultValue?: string }) => opts?.defaultValue ?? key) as never}
      voiceDictation={{ state: "idle", error: "", toggle: vi.fn() } as never}
    />
  );
}

function StandaloneBarHarness() {
  const ref = useRef<HTMLTextAreaElement | null>(null);
  const [val, setVal] = useState("3$X^2$");
  return (
    <div>
      <textarea
        ref={ref}
        aria-label="Quiz answer"
        value={val}
        onChange={(e) => setVal(e.target.value)}
      />
      <MathTextareaBar textareaRef={ref} value={val} onChange={setVal} />
    </div>
  );
}

describe("WrittenAnswer inline KaTeX rendering and MathTextareaBar preview", () => {
  it("renders formula-palette insertions as inline KaTeX chips inside WrittenAnswer instead of raw code", async () => {
    const { container } = render(<WrittenAnswerHarness initial="3" />);
    const textarea = screen.getByLabelText("Your answer") as HTMLTextAreaElement;
    textarea.setSelectionRange(1, 1);

    fireEvent.click(screen.getByRole("button", { name: "Insert formula or symbol" }));
    const dialog = await screen.findByRole("dialog", {
      name: "STEM formula and symbol palette",
    });
    expect(dialog).toBeInTheDocument();

    // Type X^2 in the visual editor fallback input and commit.
    const visualFallback = screen.getByLabelText("Visual formula editor");
    fireEvent.change(visualFallback, { target: { value: "X^2" } });
    fireEvent.click(screen.getByRole("button", { name: "Insert formula" }));

    // Answer box immediately switches to InlineMathEditor with a rendered KaTeX chip.
    const richEditor = await screen.findByTestId("inline-math-rich-editor");
    expect(richEditor).toBeInTheDocument();
    const chip = container.querySelector('[data-math-chip="true"]') as HTMLElement | null;
    expect(chip).not.toBeNull();
    expect(chip?.dataset.tex).toBe("X^2");
    expect(chip?.querySelector(".katex")).not.toBeNull();
    expect(textarea.className).toContain("sr-only");

    // Clicking the rendered chip reopens the visual editor preloaded with X^2.
    fireEvent.mouseDown(chip!);
    const reopenedDialog = await screen.findByRole("dialog", {
      name: "STEM formula and symbol palette",
    });
    expect(reopenedDialog).toBeInTheDocument();
    expect((screen.getByLabelText("Visual formula editor") as HTMLInputElement).value).toBe("X^2");
  });

  it("keeps rendered inline math active without exposing a raw LaTeX source toggle button", async () => {
    const { container } = render(<WrittenAnswerHarness initial="3$X^2$" />);
    const richEditor = await screen.findByTestId("inline-math-rich-editor");
    expect(richEditor).toBeInTheDocument();

    expect(screen.queryByRole("button", { name: "LaTeX 源码" })).toBeNull();
    expect(screen.queryByRole("button", { name: "LaTeX source" })).toBeNull();
    expect(container.querySelector('[data-math-source-toggle="true"]')).toBeNull();

    const chip = container.querySelector('[data-math-chip="true"]') as HTMLElement | null;
    expect(chip).not.toBeNull();
    expect(chip?.className).toContain("[&_.katex]:text-[1.3em]");
    expect(chip?.className).toContain("align-baseline");
    expect(chip?.className).toContain("bg-transparent");
    expect(chip?.className).not.toContain("bg-primary/[0.06]");
  });

  it("renders submitted math answers with KaTeX when revealed instead of a raw disabled textarea", () => {
    render(<WrittenAnswerHarness initial="3$X^2$" revealed />);
    const renderedSubmitted = screen.getByTestId("practice-submitted-math-answer");
    expect(renderedSubmitted).toBeInTheDocument();
    expect(renderedSubmitted.querySelector(".katex")).not.toBeNull();
  });

  it("shows live KaTeX preview in standalone MathTextareaBar even when the formula has no syntax error", async () => {
    const { container } = render(<StandaloneBarHarness />);
    await waitFor(() => {
      expect(container.querySelector('[data-math-preview-strip="true"]')).not.toBeNull();
    });
    expect(container.querySelector('[data-math-preview-strip="true"] .katex')).not.toBeNull();
  });
});
