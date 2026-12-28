'use client'

import { useEffect, useSyncExternalStore, useCallback } from 'react'
import { apiFetch, apiUrl } from '@/lib/api'
import { isDesktopRuntime } from '@/lib/runtime-surface-policy'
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
  pending: Promise<T[] | null> | null
  error: boolean
  listeners: Set<() => void>
  value: T[] | null
}

// The route gate needs the server's selection. Diagnostics also inspect installed packages and executables.
const navigation: Inventory<NavigationModule> = { url: '/api/modules?view=navigation', pending: null, value: null, error: false, listeners: new Set() }
const diagnostics: Inventory<ModuleStatus> = { url: '/api/modules', pending: null, value: null, error: false, listeners: new Set() }

// All mounted gates share one recovery window, including time spent waiting
// for the desktop host to admit the first API request.
async function fetchInventory<T extends NavigationModule>(url: string): Promise<T[]> {
  // The native host can be waiting on its 180s backend / 240s frontend probes.
  // Cap attempts separately so immediate failures cannot cause a request storm.
  const deadline = Date.now() + (isDesktopRuntime() ? 240_000 : 60_000)
  let backoff = 350
  for (let attempt = 0; ; attempt++) {
    let status = 0
    try {
      const timeoutMs = Math.min(30_000, deadline - Date.now())
      if (timeoutMs <= 0) throw new Error('Module inventory unavailable')
      const response = await apiFetch(apiUrl(url), { timeoutMs })
      status = response.status
      if (!response.ok) throw new Error('Module inventory unavailable')
      const result = await response.json() as { modules?: T[] }
      if (!Array.isArray(result?.modules) || result.modules.some(module =>
        !module || typeof module.id !== 'string' ||
        typeof module.installed !== 'boolean' || typeof module.enabled !== 'boolean' ||
        !Array.isArray(module.navigation) || !module.navigation.every(path => typeof path === 'string')
      )) throw new Error('Invalid module inventory')
      return result.modules
    } catch (error) {
      const temporary = [408, 500, 502, 503, 504].includes(status) ||
        (!status && (error instanceof TypeError ||
          ((error instanceof Error || error instanceof DOMException) && error.name === 'TimeoutError'))) ||
        (attempt === 0 && status === 200 && error instanceof SyntaxError)
      if (!temporary || attempt >= 12 || Date.now() + backoff >= deadline) throw error
      await new Promise(resolve => setTimeout(resolve, backoff))
      backoff = Math.min(backoff * 2, 5_000)
    }
  }
}

function readModules<T extends NavigationModule>(inventory: Inventory<T>, refresh = false) {
  if (inventory.pending) return inventory.pending
  if (!refresh && inventory.value && !inventory.error) return Promise.resolve(inventory.value)
  const request = fetchInventory<T>(inventory.url)
    .then(list => {
      inventory.value = list
      inventory.error = false
      markFocusRevalidated(`modules:${inventory.url}`)
      return list
    })
    .catch(() => {
      // A rejected promise must not pin the next navigation to the error state.
      inventory.value = null
      inventory.error = true
      return null
    })
    .finally(() => {
      inventory.pending = null
      inventory.listeners.forEach(notify => notify())
    })
  inventory.pending = request
  if (inventory.error) {
    inventory.error = false
    inventory.listeners.forEach(notify => notify())
  }
  return request
}

function useInventory<T extends NavigationModule>(inventory: Inventory<T>) {
  const subscribe = useCallback((notify: () => void) => {
    inventory.listeners.add(notify)
    // A failed navigation can mount a fallback tree that reads this store.
    // Joining the same view must not restart the request and hide that tree.
    if (inventory.listeners.size === 1) void readModules(inventory)
    return () => { inventory.listeners.delete(notify) }
  }, [inventory])
  const state = useSyncExternalStore<T[] | false | null>(
    subscribe,
    () => inventory.error ? false : inventory.value,
    () => null,
  )
  const reload = useCallback(() => { void readModules(inventory, true) }, [inventory])
  useEffect(() => {
    const unsubscribe = subscribeFocusRevalidate(
      `modules:${inventory.url}`,
      reload,
      { cooldownMs: 60_000 },
    )
    const recover = () => { if (inventory.error) reload() }
    window.addEventListener('online', recover)
    return () => {
      window.removeEventListener('online', recover)
      unsubscribe()
    }
  }, [inventory, reload])
  const modules = state || null
  return { modules, error: state === false, reload, available: (path: string) => modules !== null && moduleRouteAvailable(path, modules) }
}

export function useModules() {
  return useInventory(navigation)
}

export function useModuleDiagnostics() {
  return useInventory(diagnostics)
}
