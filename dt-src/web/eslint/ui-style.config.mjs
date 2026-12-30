import { readFileSync } from 'node:fs'
import uiStylePlugin from './ui-style-plugin.mjs'

const ratchet = JSON.parse(readFileSync(new URL('../scripts/ui-debt-ratchet.json', import.meta.url), 'utf8'))
const legacyFiles = Object.entries(ratchet.legacyFiles).flatMap(([dir, names]) =>
  names.map(name => (dir + '/' + name).replaceAll('[', '[[]'))
)

const uiStyleConfig = [
  {
    files: ['{app,components,features,shared,hooks,lib,context}/**/*.{js,jsx,ts,tsx}'],
    plugins: { ui: uiStylePlugin },
    rules: { 'ui/boundary': ['error', { clean: true }] },
  },
  {
    files: legacyFiles,
    rules: { 'ui/boundary': ['warn', { clean: false }] },
  },
]

export default uiStyleConfig
