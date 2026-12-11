'use client'

import { useEffect, useState, useCallback } from 'react'
import { apiFetch, apiUrl } from '@/lib/api'
import {
  markFocusRevalidated,
  subscribeFocusRevalidate,
} from '@/lib/focus-revalidate'

interface NavigationModule {
  id: string
  installed: boolean
  enabled: boolean
  navigation: string[]
}

export interface ModuleStatus extends NavigationModule {
  ready: boolean
  issues: string[]
}

export function moduleRouteAvailable(path: string, modules: NavigationModule[]): boolean {
  if (!Array.isArray(modules) || modules.length === 0) return true
  const owners = modules.filter(module => Array.isArray(module.navigation) && module.navigation.some(
    prefix => path === prefix || path.startsWith(`${prefix}/`)
  ))
  return owners.length === 0 || owners.every(module => module.installed && module.enabled)
}

interface Inventory<T> {
  url: string
  pending: Promise<T[]> | null
  value: T[] | null
}

// The route gate needs the server's selection. Diagnostics also inspect installed packages and executables.
const navigation: Inventory<NavigationModule> = { url: '/api/modules?view=navigation', pending: null, value: null }
const diagnostics: Inventory<ModuleStatus> = { url: '/api/modules', pending: null, value: null }

function readModules<T>(inventory: Inventory<T>) {
  if (!inventory.pending) {
    inventory.pending = apiFetch(apiUrl(inventory.url))
      .then(async response => {
        if (!response.ok) throw new Error('Module inventory unavailable')
        const result = await response.json() as { modules?: T[] }
        const list = Array.isArray(result?.modules) ? result.modules : []
        inventory.value = list
        markFocusRevalidated(`modules:${inventory.url}`)
        return list
      })
  }
  return inventory.pending
}

function clearPending<T>(inventory: Inventory<T>) {
  inventory.pending = null
}

function useInventory<T extends NavigationModule>(inventory: Inventory<T>) {
  const [modules, setModules] = useState<T[] | null>(() => inventory.value)
  const [error, setError] = useState(false)
  const [revision, setRevision] = useState(0)
  const reload = useCallback(() => {
    clearPending(inventory)
    setError(false)
    setRevision(value => value + 1)
  }, [inventory])
  useEffect(() => {
    let active = true
    void readModules(inventory)
      .then(result => { if (active) setModules(result) })
      .catch(() => { if (active) setError(true) })
    const unsubscribe = subscribeFocusRevalidate(
      `modules:${inventory.url}`,
      reload,
      { cooldownMs: 60_000 },
    )
    return () => { active = false; unsubscribe() }
  }, [inventory, revision, reload])
  return { modules, error, reload, available: (path: string) => modules !== null && moduleRouteAvailable(path, modules) }
}

export function useModules() {
  return useInventory(navigation)
}

export function useModuleDiagnostics() {
  return useInventory(diagnostics)
}
