/** Build the shared notebook payload for transcript-based workspaces. */

import type { MessageItem } from "@/features/chat/ChatStateAdapter";
import { plainTextPreview } from "@/lib/chat-outline";
import { plainMathLabel } from "@/lib/session-title";

/** Only remove disclosure markup in labels. Save the original transcript verbatim. */
export function notebookPreview(text: string): string {
  return plainMathLabel(withoutFoldTags(text).replace(/\s+/g, " ").trim());
}

function withoutFoldTags(text: string): string {
  return text.replace(/<\/?(?:details|summary)\b[^<>]*>/gi, " ");
}

/** Convert complete formulas before taking a short, editable title. */
export function notebookTitle(text: string, length = 80): string {
  const singleLineMath = withoutFoldTags(text).replace(/\\\[[\s\S]*?\\\]|\$\$[^$]+\$\$/g, (math) =>
    math.replace(/\s+/g, " "),
  );
  return plainTextPreview(plainMathLabel(singleLineMath), length);
}

export interface ConversationNotebookSaveOptions {
  source: string;
  fallbackTitle: string;
  activeCapability: string | null;
  language: string;
  sessionId: string | null;
  sourceMessageId?: number;
}

/**
 * Chat, Mastery Study, and Immersive Reading all save the same selectable
 * transcript record. Keep the payload contract here so restoring the action
 * on a workspace cannot create a subtly different notebook record (#1182).
 */
export function buildConversationNotebookSave(
  messages: MessageItem[],
  options: ConversationNotebookSaveOptions,
) {
  const modalMessages = messages.map((message) => ({
    role: message.role,
    content: message.content,
    capability: message.capability,
  }));
  if (!messages.length) return { modalMessages, payload: null };

  const question = messages.find((message) => message.role === "user");
  const title = notebookTitle(question?.content || "") || notebookTitle(options.fallbackTitle);

  return {
    modalMessages,
    payload: {
      recordType: "chat" as const,
      title,
      // The modal rebuilds these from the learner's selected messages.
      userQuery: "",
      output: "",
      metadata: {
        source: options.source,
        capability: options.activeCapability || options.source,
        ui_language: options.language,
        session_id: options.sessionId,
        ...(options.sourceMessageId !== undefined ? { source_message_id: options.sourceMessageId } : {}),
        total_message_count: messages.length,
      },
    },
  };
}
