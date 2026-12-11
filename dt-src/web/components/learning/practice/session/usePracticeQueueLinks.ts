import { useEffect, useRef, useState } from 'react'
import { getEntryLinks, type EntryLinks } from '@/lib/notebook-api'

type Item = { id: number; content_workspace_id?: string | null }
const key = (workspaceId: string | undefined, id: number) => JSON.stringify([workspaceId ?? '', id])

export function usePracticeQueueLinks(items: Item[], fallback?: string) {
  const batches = useRef(new Map<string, Promise<Record<number, EntryLinks>>>())
  const [links, setLinks] = useState<Record<string, EntryLinks>>({})
  useEffect(() => {
    let active = true
    const groups = new Map<string | undefined, Set<number>>()
    for (const item of items) {
      const scope = item.content_workspace_id || fallback
      if (!groups.has(scope)) groups.set(scope, new Set())
      groups.get(scope)!.add(item.id)
    }
    for (const [scope, ids] of groups) {
      const ordered = [...ids].sort((a,b) => a-b)
      for (let offset = 0; offset < ordered.length; offset += 100) {
        const batch = ordered.slice(offset,offset+100)
        const batchKey = JSON.stringify([scope, batch])
        let request = batches.current.get(batchKey)
        if (!request) {
          request = getEntryLinks(batch,scope)
          batches.current.set(batchKey,request)
        }
        void request.then(result => {
          if (!active) return
          setLinks(previous => {
            const next = { ...previous }
            for (const id of batch) if (result[id]) next[key(scope,id)] = result[id]
            return next
          })
        }).catch(() => batches.current.delete(batchKey))
      }
    }
    return () => { active = false }
  }, [fallback, items])
  return (workspaceId: string | undefined, id: number) => links[key(workspaceId,id)]
}
