'use client'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import MarkdownRenderer from '@/components/common/MarkdownRenderer'
import { useAuthStatus } from '@/hooks/useAuthStatus'
import {
  EMPTY_CHAT_MARKDOWN_NOTE_DRAFT,
  loadChatMarkdownNoteDraft,
  saveChatMarkdownNoteDraft,
  type ChatMarkdownNoteDraft,
} from '@/lib/chat-markdown-note'

export default function ChatMarkdownNoteTab({ sessionId }: { sessionId: string | null }) {
  const { t } = useTranslation()
  const auth = useAuthStatus()
  const owner =
    !auth.loading && auth.statusAvailable ? (auth.enabled ? auth.userId : 'local') : null
  const storageKey = owner ? `${owner}:${sessionId ?? ''}` : null
  const [edits, setEdits] = useState<{ key: string; draft: ChatMarkdownNoteDraft } | null>(null)
  const [preview, setPreview] = useState(false)

  const draft =
    storageKey === null || owner === null
      ? EMPTY_CHAT_MARKDOWN_NOTE_DRAFT
      : edits?.key === storageKey
        ? edits.draft
        : loadChatMarkdownNoteDraft(owner, sessionId)

  const updateDraft = (patch: Partial<Pick<ChatMarkdownNoteDraft, 'title' | 'content'>>) => {
    const next: ChatMarkdownNoteDraft = {
      ...draft,
      ...patch,
    }
    if (storageKey && owner) {
      setEdits({ key: storageKey, draft: next })
      saveChatMarkdownNoteDraft(owner, sessionId, next)
    }
  }

  return (
    <div className="flex h-full flex-col gap-3 p-4 text-sm">
      <div className="flex items-center justify-between gap-2">
        <input
          type="text"
          value={draft.title}
          onChange={(event) => updateDraft({ title: event.target.value })}
          placeholder={t('Conversation notes')}
          aria-label={t('Title')}
          className="min-w-0 flex-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-sm font-medium text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
        />
        <div
          role="group"
          aria-label={t('Preview')}
          className="inline-flex shrink-0 rounded-lg border border-[var(--border)] bg-[var(--secondary)] p-0.5 text-xs"
        >
          <button
            type="button"
            aria-pressed={!preview}
            onClick={() => setPreview(false)}
            className={`rounded-md px-2.5 py-1 font-medium ${
              !preview
                ? 'bg-[var(--card)] text-[var(--foreground)]'
                : 'text-[var(--muted-foreground)] hover:text-[var(--foreground)]'
            }`}
          >
            {t('Edit')}
          </button>
          <button
            type="button"
            aria-pressed={preview}
            onClick={() => setPreview(true)}
            className={`rounded-md px-2.5 py-1 font-medium ${
              preview
                ? 'bg-[var(--card)] text-[var(--foreground)]'
                : 'text-[var(--muted-foreground)] hover:text-[var(--foreground)]'
            }`}
          >
            {t('Preview')}
          </button>
        </div>
      </div>

      <p className="text-xs text-[var(--muted-foreground)]">
        {t('chatNote.localOnlyNotice', {
          defaultValue: '草稿自动保存在本地浏览器中（支持 Markdown 与 LaTeX 公式预览）。',
        })}
      </p>

      {preview ? (
        <div className="min-h-0 flex-1 overflow-y-auto rounded-xl border border-[var(--border)] bg-[var(--card)] p-3">
          {draft.content.trim() ? (
            <MarkdownRenderer content={draft.content} enableMath />
          ) : (
            <p className="text-xs text-[var(--muted-foreground)]">
              {t('Keep your ideas beside the conversation.')}
            </p>
          )}
        </div>
      ) : (
        <textarea
          value={draft.content}
          onChange={(event) => updateDraft({ content: event.target.value })}
          placeholder={t('Keep your ideas beside the conversation.')}
          aria-label={t('Conversation notes')}
          className="min-h-0 flex-1 w-full resize-none rounded-xl border border-[var(--border)] bg-[var(--card)] p-3 font-mono text-xs leading-relaxed text-[var(--foreground)] outline-none focus:border-[var(--ring)]"
        />
      )}
    </div>
  )
}
