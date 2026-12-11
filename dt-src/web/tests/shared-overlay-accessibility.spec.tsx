import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { expect, it, vi } from 'vitest'
import { initI18n } from '@/i18n/init'
import { Dialog } from '@/shared/ui/Dialog'
import { WarmSelect } from '@/shared/ui/WarmSelect'

initI18n('en')

it('commits IME input and dismisses only the top popover or dialog', async () => {
  const select = vi.fn()
  function Example() {
    const [outer, setOuter] = useState(false)
    const [inner, setInner] = useState(false)
    return (
      <>
        <button onClick={() => setOuter(true)}>Open settings</button>
        <Dialog open={outer} title="Settings" onClose={() => setOuter(false)}>
          <button onClick={() => setInner(true)}>Choose language</button>
          <Dialog open={inner} title="Language" onClose={() => setInner(false)}>
            <WarmSelect
              ariaLabel="Language list"
              value="en"
              onChange={select}
              searchable
              options={[
                { value: 'en', label: 'English' },
                { value: 'zh', label: '中文' },
              ]}
            />
          </Dialog>
        </Dialog>
      </>
    )
  }
  const root = render(<Example />)
  const trigger = screen.getByRole('button', { name: 'Open settings' })
  trigger.focus()
  fireEvent.click(trigger)
  const outer = screen.getByRole('dialog', { name: 'Settings' })
  expect(root.container.contains(outer)).toBe(false)
  const nested = screen.getByRole('button', { name: 'Choose language' })
  nested.focus()
  fireEvent.click(nested)
  const combo = screen.getByRole('combobox')
  combo.focus()
  fireEvent.keyDown(combo, { key: 'Enter', keyCode: 229 })
  expect(screen.queryByRole('listbox')).toBeNull()
  fireEvent.keyDown(combo, { key: 'Enter' })
  const menu = screen.getByRole('listbox')
  expect(menu).toHaveClass('z-modal-popover')
  const input = menu.querySelector('input')!
  fireEvent.keyDown(input, { key: 'Enter', isComposing: true })
  expect(select).not.toHaveBeenCalled()
  fireEvent.keyDown(input, { key: 'Escape' })
  expect(screen.queryByRole('listbox')).toBeNull()
  expect(screen.getByRole('dialog', { name: 'Language' })).toBeVisible()
  expect(combo).toHaveFocus()
  fireEvent.keyDown(combo, { key: 'Escape' })
  expect(screen.queryByRole('dialog', { name: 'Language' })).toBeNull()
  expect(outer).toBeVisible()
  expect(document.body.style.overflow).toBe('hidden')
  await waitFor(() => expect(nested).toHaveFocus())
  fireEvent.keyDown(nested, { key: 'Escape' })
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(trigger).toHaveFocus()
  expect(document.body.style.overflow).not.toBe('hidden')
})
