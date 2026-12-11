import { createContext } from 'react'
import { isImeComposing } from '@/lib/ime'

export const OverlayDepth = createContext(0)

type Layer = { root: HTMLElement; modal: boolean; onEscape: () => void; depth: number }
const layers: Layer[] = []
let originalOverflow = ''

function topLayer() {
  return layers.reduce<Layer | undefined>(
    (top, layer) => (!top || layer.depth >= top.depth ? layer : top),
    undefined
  )
}

function onKeyDown(event: KeyboardEvent) {
  if (event.key !== 'Escape' || event.defaultPrevented || isImeComposing(event)) return
  const top = topLayer()
  if (!top) return
  event.preventDefault()
  event.stopPropagation()
  event.stopImmediatePropagation()
  top.onEscape()
}

export function isTopOverlay(root: HTMLElement | null) {
  return !!root && topLayer()?.root === root
}

export function registerOverlay(layer: Layer) {
  if (layers.length === 0) document.addEventListener('keydown', onKeyDown, true)
  if (layer.modal && !layers.some(entry => entry.modal)) {
    originalOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
  }
  layers.push(layer)
  return () => {
    const index = layers.indexOf(layer)
    if (index < 0) return
    layers.splice(index, 1)
    if (layer.modal && !layers.some(entry => entry.modal))
      document.body.style.overflow = originalOverflow
    if (!layers.length) document.removeEventListener('keydown', onKeyDown, true)
  }
}
