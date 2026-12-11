import { describe, expect, it } from 'vitest'
import { prepareBrowserSpeech } from '@/lib/browser-math-speech'

describe('offline browser speech', () => {
  it('reads the whole script atom and respects language from the prose', async () => {
    const zh = await prepareBrowserSpeech('我们用 $x_\\alpha$ 来学习这个公式。')
    const en = await prepareBrowserSpeech('Use $x_\\alpha$ to solve the equation.')
    expect(zh).toMatchObject({ language: 'zh' })
    expect(zh.text).toMatch(/x 下标 阿尔法/)
    expect(en.text).toMatch(/x sub alpha/)
    expect(en.text).not.toContain('\\')
  })
  it('preserves prices and hides equations inside code fences', async () => {
    const text =
      'Price $5 and $10.\n' +
      String.fromCharCode(96).repeat(3) +
      '\n$$x$$\n' +
      String.fromCharCode(96).repeat(3) +
      '\nThen $\\frac{1}{2}$.'
    const out = await prepareBrowserSpeech(text, 'en')
    expect(out.text).toContain('$5 and $10.')
    expect(out.text).not.toContain('$$x$$')
    expect(out.text).toContain('1 over 2')
  })
  it('retains both exponents in the requested speech language', async () => {
    const text = '$x^2 + y^3$'
    expect((await prepareBrowserSpeech(text, 'en')).text).toContain('x squared plus y cubed')
    expect((await prepareBrowserSpeech(text, 'zh')).text).toContain('x 的平方 加 y 的立方')
  })
})
