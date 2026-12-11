import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { SampleWalkthroughPicker } from '@/components/chat/home/onboarding/SampleWalkthroughPicker'
import * as practice from '@/lib/practice-export-api'
import workbooks from '@/lib/sample-workbooks.json'

vi.mock('@/lib/beta-telemetry', () => ({ recordBetaEvent: vi.fn() }))
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (key: string) => key }) }))
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

it.each([
  ['stem_math', 'stem', 'en'],
  ['stem_math', 'stem', 'zh'],
  ['humanities_reading', 'humanities', 'en'],
  ['humanities_reading', 'humanities', 'zh'],
  ['exam_cert', 'exam-cert', 'en'],
  ['exam_cert', 'exam-cert', 'zh'],
] as const)(
  'renders the original highlighted first page before installation of %s (%s / %s)',
  async (id, suffix, language) => {
    let finish!: (value: practice.InstalledSamplePack) => void
    vi.spyOn(practice, 'installSamplePack').mockImplementation(
      () =>
        new Promise(resolve => {
          finish = resolve
        })
    )
    const onOpen = vi.fn()
    render(<SampleWalkthroughPicker language={language} onOpen={onOpen} />)
    fireEvent.click(screen.getByTestId(`wizard-sample-install-${suffix}`))
    expect(screen.getByRole('article').querySelector('mark')?.textContent).toBe(
      workbooks[id][language].highlight
    )
    expect(screen.getByText('samplePreview.download').getAttribute('href')).toBe(
      `/sample-workbooks/${id}-${language}.pdf`
    )
    expect(screen.queryByTestId('wizard-sample-open-reader')).toBeNull()
    const saved = {
      pack_id: id,
      title: 'Workbook',
      material_id: 'document',
      workspace_id: 'workspace',
      question_count: 3,
      read_href: '/learning/reading/workspace?material=document',
      practice_href: '/learning/practice',
      installed_at: 1,
    }
    finish(saved)
    fireEvent.click(await screen.findByTestId('wizard-sample-open-reader'))
    expect(onOpen).toHaveBeenCalledWith(saved.read_href)
  }
)

it('keeps the workbook readable and offers retry when persistence fails', async () => {
  const install = vi.spyOn(practice, 'installSamplePack').mockRejectedValue(new Error('Offline'))
  render(<SampleWalkthroughPicker language="en" onOpen={vi.fn()} />)
  fireEvent.click(screen.getByTestId('wizard-sample-install-exam-cert'))
  fireEvent.click(await screen.findByText('samplePreview.retry'))
  await waitFor(() => expect(install).toHaveBeenCalledTimes(2))
  expect(screen.getByRole('article').textContent).toContain('$199')
})

it('keeps the latest workbook selected when two installs finish out of order', async () => {
  let finishFirst!: (value: practice.InstalledSamplePack) => void
  const exam = {
    pack_id: 'exam_cert' as const,
    title: workbooks.exam_cert.en.title,
    material_id: 'exam',
    workspace_id: 'exam-collection',
    question_count: 3,
    read_href: '/learning/reading/exam-collection?material=exam&unit=1',
    practice_href: '/learning/practice',
  }
  vi.spyOn(practice, 'installSamplePack')
    .mockImplementationOnce(
      () =>
        new Promise(resolve => {
          finishFirst = resolve
        })
    )
    .mockResolvedValueOnce(exam)
  render(<SampleWalkthroughPicker language="en" onOpen={vi.fn()} />)
  fireEvent.click(screen.getByTestId('wizard-sample-install-stem'))
  fireEvent.click(screen.getByText('samplePreview.back'))
  fireEvent.click(screen.getByTestId('wizard-sample-install-exam-cert'))
  await screen.findByTestId('wizard-sample-open-reader')
  finishFirst({ ...exam, pack_id: 'stem_math', read_href: '/learning/reading/stem-collection' })
  await Promise.resolve()
  expect(screen.getByTestId('wizard-sample-open-reader').getAttribute('href')).toContain(
    'exam-collection'
  )
  expect(screen.getByRole('article').querySelector('mark')?.textContent).toBe(
    workbooks.exam_cert.en.highlight
  )
})
