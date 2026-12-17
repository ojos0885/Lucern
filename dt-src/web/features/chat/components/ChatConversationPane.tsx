"use client";

import {
  memo,
  type ClipboardEventHandler,
  type ComponentProps,
  type KeyboardEventHandler,
  type MouseEventHandler,
  type ReactNode,
  type RefObject,
} from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { TurnNavigator as TurnNavigatorType } from "@/components/chat/home/TurnNavigator";
import { ChatFollowPill } from "@/components/chat/home/ChatFollowPill";
import type SelectionActionsType from "@/features/chat/components/SelectionActions";

const TurnNavigator = dynamic(
  () =>
    import("@/components/chat/home/TurnNavigator").then(
      (mod) => mod.TurnNavigator,
    ),
  { ssr: false },
);

const SelectionActions = dynamic(
  () => import("@/features/chat/components/SelectionActions"),
  { ssr: false },
);

type SelectionProps = ComponentProps<typeof SelectionActionsType>;
type OutlineEntries = ComponentProps<typeof TurnNavigatorType>["entries"];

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

export const ChatConversationPane = memo(function ChatConversationPane({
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
        style={{
          paddingBottom: hasMessages ? "112px" : "24px",
          scrollPaddingBottom: hasMessages ? "128px" : "24px",
        }}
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
            data-chat-scroll-end="true"
            className={hasMessages ? "h-10 w-full shrink-0" : "h-px w-full shrink-0"}
          />
        </div>
      </div>

      {isScrolledAway && <ChatFollowPill isStreaming={isStreaming} onJumpToBottom={onJumpToBottom} />}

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
      {chatOutline.length >= 3 ? (
        <TurnNavigator
          entries={chatOutline}
          scrollRootRef={messagesContainerRef}
          onJump={onJumpToTurn}
          onJumpToBottom={onJumpToBottom}
        />
      ) : null}
    </div>
  );
});
