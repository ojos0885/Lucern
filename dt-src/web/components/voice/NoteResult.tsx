'use client'

import dynamic from 'next/dynamic'
import { useCallback, useMemo, useRef } from 'react'
import { apiUrl } from '@/lib/api'
import { setPendingPrompt } from '@/lib/pending-prompt'
import type { VisualizeResult } from '@/lib/visualize-types'
import { AudioClipPlayer, AudioOverviewPlayer } from '@/components/voice/AudioOverviewPlayer'
import { pairAudioWithManifests } from '@/components/voice/audio-player-types'

const Visual = dynamic(() => import('@/components/visualize/VisualizationViewer'), { ssr: false })

interface WorkspaceResultItem {
  url?: string
  mime_type?: string
  filename?: string
  title?: string
}

export default function NoteResult({ payload }: { payload: Record<string, unknown> }) {
  const rootRef = useRef<HTMLDivElement>(null)

  const handleAskSegment = useCallback((prompt: string) => {
    const detail = { prompt, handled: false }
    rootRef.current?.dispatchEvent(
      new CustomEvent('note-ask-prompt', {
        bubbles: true,
        detail,
      })
    )
    if (!detail.handled) {
      setPendingPrompt(prompt, 'chat')
    }
  }, [])

  const items = useMemo(
    () =>
      Array.isArray(payload.workspace_items)
        ? (payload.workspace_items as WorkspaceResultItem[])
        : [],
    [payload.workspace_items]
  )

  const { manifestByAudioIndex, consumedManifestIndices } = useMemo(
    () => pairAudioWithManifests(items),
    [items]
  )

  if (payload.renderer && payload.payload) {
    return <Visual result={payload as unknown as VisualizeResult} />
  }

  return (
    <div ref={rootRef} className="space-y-2.5">
      {items.map((item, i) => {
        if (consumedManifestIndices.has(i)) return null
        const url = String(item.url || '')
        if (!/^(https?:\/\/|\/(?!\/))/.test(url)) return null
        const mime = String(item.mime_type || '')
        const filename = String(item.filename || '')
        const title = String(item.title || item.filename || '')
        const pairedManifest = manifestByAudioIndex.get(i)

        if (mime.startsWith('audio/') || /\.(?:wav|mp3|m4a|ogg)$/i.test(filename)) {
          if (pairedManifest?.url) {
            return (
              <AudioOverviewPlayer
                key={url || i}
                audioUrl={url}
                manifestUrl={String(pairedManifest.url)}
                title={title}
                filename={filename}
                onAskSegment={(prompt) => handleAskSegment(prompt)}
                compact
              />
            )
          }
          return <AudioClipPlayer key={url || i} audioUrl={url} title={title} />
        }

        return (
          <div key={i}>
            {mime.startsWith('video/') ? (
              <video className="w-full" controls preload="none" src={apiUrl(url)} />
            ) : mime.startsWith('image/') ? (
              // Generated assets use authenticated/scoped API URLs, not Next's image proxy.
              // eslint-disable-next-line @next/next/no-img-element
              <img className="h-auto max-w-full rounded-md" src={apiUrl(url)} alt={title} />
            ) : (
              <a className="text-[var(--primary)] underline" href={apiUrl(url)}>
                {String(item.filename || item.title || '')}
              </a>
            )}
          </div>
        )
      })}
    </div>
  )
}
