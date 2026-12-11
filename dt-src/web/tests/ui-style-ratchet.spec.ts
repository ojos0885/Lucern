import { ESLint } from 'eslint'
import { describe, expect, it } from 'vitest'
import { compareRatchet } from '../scripts/ui-ratchet.mjs'

describe('UI rules at the source file boundary', () => {
  const eslint = new ESLint({
    overrideConfigFile: 'eslint/ui-style.config.mjs',
    overrideConfig: [{
      files: ['**/*.tsx'],
      languageOptions: { parserOptions: { ecmaFeatures: { jsx: true } } },
    }],
  })
  const legacy = 'components/SessionList.tsx'
  const fresh = 'features/example/PracticeCard.tsx'

  async function findings(filename: string, jsx: string) {
    const [result] = await eslint.lintText(
      'export default function View() { return ' + jsx + '; }',
      { filePath: filename }
    )
    return result.messages
      .filter(message => message.ruleId === 'ui/boundary')
      .map(message => message.severity)
  }

  it('warns on old transition debt and rejects the same debt in a newly split file', async () => {
    const button = '<button className="transition-all" />'
    expect(await findings(legacy, button)).toEqual([1])
    expect(await findings('app/(workspace)/learning/mastery/[pathId]/page.tsx', button)).toEqual([1])
    expect(await findings(fresh, button)).toEqual([2])
  })

  it('requires semantic colors and the shared dialog in new feature code', async () => {
    expect(await findings(fresh, '<section role="dialog" className="bg-blue-500" />')).toEqual([
      2, 2,
    ])
    expect(
      await findings(
        fresh,
        '<button className="bg-primary text-primary-foreground transition-colors" />'
      )
    ).toEqual([])
  })

  it('allows retiring legacy debt and blocks raising caps or adding exemptions', () => {
    const previous = { limits: { palette: 3 }, legacyFiles: { features: ['Old.tsx'] } }
    expect(compareRatchet({ limits: { palette: 2 }, legacyFiles: {} }, previous)).toEqual([])
    expect(
      compareRatchet({ limits: { palette: 4 }, legacyFiles: { features: ['New.tsx'] } }, previous)
    ).toHaveLength(2)
    expect(compareRatchet({ limits: {}, legacyFiles: {} }, previous)).toHaveLength(1)
  })
})
