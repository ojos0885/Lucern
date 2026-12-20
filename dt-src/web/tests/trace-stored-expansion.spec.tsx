import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { StreamEvent } from "@/features/chat/model/protocol";
import { AssistantActivity } from "@/features/chat/trace";
import { initI18n } from "@/i18n/init";

initI18n("en");

/**
 * A finished turn keeps only a compact preview in memory, and that preview
 * drops ``thinking``. For a round that called no tools, thinking *is* the
 * whole trace — so the preview holds nothing renderable.
 *
 * That created a circle: no rows meant the header rendered as not expandable,
 * not expandable meant the click that fetches the full trace could never fire,
 * and so the rows could never arrive. A reasoning model's thinking was visible
 * while it streamed and gone the moment the turn finished, with the "已完成"
 * header refusing to open.
 */
const SETTLED_PREVIEW = [
  {
    type: "result",
    stage: "responding",
    content: "",
    metadata: {},
    timestamp: 1_000,
  },
] as unknown as StreamEvent[];

const FETCHED_TRACE = [
  {
    type: "thinking",
    stage: "responding",
    content: "weighing the two reducers",
    metadata: { call_id: "round-1", call_kind: "agent_loop_round" },
    timestamp: 1_000,
  },
] as unknown as StreamEvent[];

describe("opening a settled trace the preview dropped", () => {
  it("keeps the streaming process compact and mounts it only on request", async () => {
    const { rerender } = render(<AssistantActivity events={FETCHED_TRACE} isStreaming processContent={<p>Long working process</p>} />);
    expect(screen.queryByText("Long working process")).toBeNull();
    await userEvent.click(screen.getByRole("button"));
    expect(screen.getByText("Long working process")).toBeVisible();
    rerender(<AssistantActivity events={SETTLED_PREVIEW} content="Answer" processContent={<p>Long working process</p>} />);
    expect(screen.getByText("Long working process")).toBeVisible();
  });
  it.each([['failed', 'Generation failed'], ['cancelled', 'Cancelled']])(
    "shows %s rather than Done when generation stops after earlier cards",
    (status, label) => {
      const events = [
        { type: 'content', metadata: { call_kind: 'quiz_question_emitted', qa_pair: { question_id: 'q_1', question: 'First accepted question' } } },
        { type: 'error', content: 'Third question could not be accepted', metadata: { turn_terminal: true, status } },
        { type: 'done', metadata: { status } },
      ] as unknown as StreamEvent[];
      render(<AssistantActivity events={events} content="Two usable questions remain." isStreaming={false} />);
      expect(screen.getByRole('status')).toHaveTextContent(label);
      expect(screen.getByText(label, { selector: 'span:not([role="status"])' })).toBeVisible();
      expect(screen.queryByText('Done')).toBeNull();
    },
  );

  it('keeps a terminal failure visible even without answer text or a stored trace', () => {
    const events = [{ type: 'error', content: '', metadata: { turn_terminal: true, status: 'failed' } }] as unknown as StreamEvent[];
    render(<AssistantActivity events={events} content="" isStreaming={false} />);
    expect(screen.getByRole('status')).toHaveTextContent('Generation failed');
    expect(screen.getByText('Generation failed', { selector: 'span:not([role="status"])' })).toBeVisible();
    expect(screen.queryByText('Done')).toBeNull();
  });

  it('does not mistake a failed provider attempt followed by success for a failed turn', () => {
    const events = [
      { type: 'error', content: 'Retryable provider error', metadata: { call_id: 'first-attempt' } },
      { type: 'done', metadata: { status: 'completed' } },
    ] as unknown as StreamEvent[];
    render(<AssistantActivity events={events} content="Completed after retry." isStreaming={false} />);
    expect(screen.getByRole('status')).toHaveTextContent('Lucern responded.');
    expect(screen.getByText('Lucern responded.', { selector: 'span:not([role="status"])' })).toBeVisible();
    expect(screen.queryByText('Generation failed')).toBeNull();
  });

  it("keeps generated process prose out of the answer while preserving explicit expansion", async () => {
    const draft = "First consider a draft explanation.\n\nNow choose the format.\n\nNext produce the card.";
    const events = [{ ...FETCHED_TRACE[0], content: draft }] as StreamEvent[];
    const { rerender } = render(
      <AssistantActivity events={events} isStreaming processContent={<p>Full process</p>} />,
    );
    expect(screen.queryByTestId("reasoning-milestone-rail")).toBeNull();
    rerender(<AssistantActivity events={events} content="An answer." processContent={<p>Full process</p>} />);
    expect(screen.queryByTestId("reasoning-milestone-rail")).toBeNull();
    expect(screen.queryByText("Full process")).toBeNull();
    await userEvent.click(screen.getByRole("button"));
    expect(screen.getByText("Full process")).toBeVisible();
  });

  it("stays expandable when the server still holds the rows", async () => {
    const onTraceToggle = vi.fn();
    render(
      <AssistantActivity
        events={SETTLED_PREVIEW}
        content="The answer."
        hasStoredTrace
        onTraceToggle={onTraceToggle}
      />,
    );

    await userEvent.click(screen.getByRole("button"));

    expect(onTraceToggle).toHaveBeenCalledWith(true);
  });

  it("says it is loading rather than opening onto nothing", async () => {
    render(
      <AssistantActivity
        events={SETTLED_PREVIEW}
        content="The answer."
        hasStoredTrace
        onTraceToggle={() => {}}
      />,
    );

    await userEvent.click(screen.getByRole("button"));

    expect(screen.getByText(/Loading the full trace/)).toBeInTheDocument();
  });

  it("renders the reasoning once the fetch replaces the preview", () => {
    const { rerender } = render(
      <AssistantActivity
        events={SETTLED_PREVIEW}
        content="The answer."
        hasStoredTrace
        onTraceToggle={() => {}}
      />,
    );

    rerender(
      <AssistantActivity
        events={FETCHED_TRACE}
        content="The answer."
        hasStoredTrace={false}
        onTraceToggle={() => {}}
      />,
    );

    expect(screen.queryByText(/Loading the full trace/)).not.toBeInTheDocument();
  });

  it("is not expandable when the server has nothing more either", () => {
    const onTraceToggle = vi.fn();
    render(
      <AssistantActivity
        events={SETTLED_PREVIEW}
        content="The answer."
        hasStoredTrace={false}
        onTraceToggle={onTraceToggle}
      />,
    );

    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByRole("status")).not.toBeNull();
    expect(onTraceToggle).not.toHaveBeenCalled();
    expect(screen.queryByText(/Loading the full trace/)).not.toBeInTheDocument();
  });
});
