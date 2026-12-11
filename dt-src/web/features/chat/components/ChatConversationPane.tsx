"use client";

import {
  type ClipboardEventHandler,
  type ComponentProps,
  type KeyboardEventHandler,
  type MouseEventHandler,
  type ReactNode,
  type RefObject,
} from "react";
import Link from "next/link";
import { ArrowDown, ArrowLeft } from "lucide-react";
import { useTranslation } from "react-i18next";
import { TurnNavigator } from "@/components/chat/home/TurnNavigator";
import { useChatStageCopy } from "@/hooks/useChatStageCopy";
import SelectionActions from "@/features/chat/components/SelectionActions";

type SelectionProps = ComponentProps<typeof SelectionActions>;
type OutlineEntries = ComponentProps<typeof TurnNavigator>["entries"];

export interface ChatConversationPaneProps {
  messagesContainerRef: RefObject<HTMLDivElement | null>;
  messagesEndRef: RefObject<HTMLDivElement | null>;
  hasMessages: boolean;
  isStreaming: boolean;
  isScrolledAway: boolean;
  returnToQuestionId: string | null;
  onScroll: () => void;
  onClick: MouseEventHandler<HTMLDivElement>;
  onCopy: ClipboardEventHandler<HTMLDivElement>;
  onMouseUp: MouseEventHandler<HTMLDivElement>;
  onKeyUp: KeyboardEventHandler<HTMLDivElement>;
  children: ReactNode;
  selectedPassage: {
    text: string;
    anchor: SelectionProps["anchor"];
  } | null;
  agents: SelectionProps["agents"];
  onAddPassageToChat: SelectionProps["onAddToChat"];
  onAskPassage: SelectionProps["onAsk"];
  onDismissPassage: SelectionProps["onDismiss"];
  chatOutline: OutlineEntries;
  onJumpToTurn: (key: string) => void;
  onJumpToBottom: () => void;
}

export function ChatConversationPane({
  messagesContainerRef,
  messagesEndRef,
  hasMessages,
  isStreaming,
  isScrolledAway,
  returnToQuestionId,
  onScroll,
  onClick,
  onCopy,
  onMouseUp,
  onKeyUp,
  children,
  selectedPassage,
  agents,
  onAddPassageToChat,
  onAskPassage,
  onDismissPassage,
  chatOutline,
  onJumpToTurn,
  onJumpToBottom,
}: ChatConversationPaneProps) {
  const { t } = useTranslation();
  const copy = useChatStageCopy();

  return (
    <div className="relative flex w-full flex-1 min-h-0 flex-col">
      <div
        ref={messagesContainerRef}
        data-chat-scroll-root="true"
        onScroll={onScroll}
        onClick={onClick}
        onCopy={onCopy}
        onMouseUp={onMouseUp}
        onKeyUp={onKeyUp}
        className={`w-full flex-1 min-h-0 overflow-y-auto [scrollbar-gutter:stable_both-edges] ${hasMessages ? "pt-6" : "pt-2 pb-6"}`}
        style={{ paddingBottom: "24px" }}
      >
        <div
          data-chat-column="true"
          className="mx-auto w-full max-w-[820px] space-y-8 px-5 sm:px-6"
        >
          {returnToQuestionId ? (
            <div data-question-return-bar="true" className="-mb-6 flex justify-start">
              <Link
                href={`/learning/practice?entry=${encodeURIComponent(returnToQuestionId)}`}
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] px-2 py-1 text-[12px] text-[var(--dt-color-ink-2)] transition-colors duration-[var(--dt-duration-short)] hover:text-[var(--dt-color-ink)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)]"
              >
                <ArrowLeft size={12} aria-hidden="true" />
                {t("Back to mistake")}
              </Link>
            </div>
          ) : null}
          {children}
          <div
            ref={messagesEndRef}
            className="h-px w-full shrink-0"
          />
        </div>
      </div>

      {isScrolledAway ? (
        <div className="pointer-events-none absolute inset-x-0 bottom-3 z-20 flex justify-center px-4">
          <button
            type="button"
            data-follow-pill="true"
            onClick={onJumpToBottom}
            className="pointer-events-auto inline-flex min-h-8 items-center gap-2 rounded-full border border-[var(--border)] bg-[var(--popover)] px-3.5 py-1.5 text-[12px] font-medium text-[var(--popover-foreground)] shadow-[var(--dt-shadow-sm,0_4px_16px_rgba(0,0,0,0.12))] transition-transform hover:scale-[1.02] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            {isStreaming ? (
              <>
                <span className="size-2 shrink-0 rounded-full bg-[var(--primary)] animate-pulse motion-reduce:animate-none" aria-hidden="true" />
                <span>{copy("generating_follow")}</span>
              </>
            ) : (
              <>
                <ArrowDown size={13} aria-hidden="true" />
                <span>{copy("back_to_bottom")}</span>
              </>
            )}
          </button>
        </div>
      ) : null}

      {selectedPassage ? (
        <SelectionActions
          text={selectedPassage.text}
          anchor={selectedPassage.anchor}
          agents={agents}
          onAddToChat={onAddPassageToChat}
          onAsk={onAskPassage}
          onDismiss={onDismissPassage}
        />
      ) : null}
      <TurnNavigator
        entries={chatOutline}
        scrollRootRef={messagesContainerRef}
        onJump={onJumpToTurn}
        onJumpToBottom={onJumpToBottom}
      />
    </div>
  );
}
