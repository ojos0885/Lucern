import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import ChapterStudyDialog from '@/components/reading/workspace/ChapterStudyDialog';
import { ChapterResumeCard } from '@/components/learning/ChapterResumeCard';
import * as api from '@/lib/chapter-study-api';
import { initI18n } from '@/i18n/init';
vi.mock('@/lib/chapter-study-api', async original => ({
  ...(await original<typeof api>()), listChapterStudies: vi.fn(), lookupChapterStudy: vi.fn(), getChapterStudy: vi.fn(), saveChapterStudy: vi.fn(), createChapterConversation: vi.fn(),
}));
vi.mock('@/components/common/PickerShell', () => ({default: ({children}: {children: React.ReactNode}) => <div>{children}</div>}));
initI18n('en');
const study: api.ChapterStudy = {study_id: 'study_one', workspace_id: 'collection', session_id: 'session_one', material_id: 'probability', material_revision: 1,
  page_from: 51, page_to: 65, title: 'Variance', goals: [{text: 'Explain variance', self_checked: false}], next_focus: 'Derive variance', note: '', resume_locator: 58, version: 1, updated_at: 1700000000, resume_available: true};
const props = {workspaceId: 'collection', sessionId: 'session_one', materialId: 'probability', revision: 1, pageFrom: 51, pageTo: 65, locator: 58,
  title: 'Variance', onClose: vi.fn(), onDiscuss: vi.fn()};
const journal = (): api.ChapterJournal => ({study: {...study}, entries: [{...study}], next_before_version: null, recorded_answers: [], answers_truncated: false});
beforeEach(() => {
  vi.clearAllMocks(); window.history.replaceState({}, '', '/learning?dt_workspace=course-a');
  vi.mocked(api.listChapterStudies).mockResolvedValue({studies: [study]});
  vi.mocked(api.lookupChapterStudy).mockResolvedValue({study});
  vi.mocked(api.getChapterStudy).mockResolvedValue(journal());
  vi.mocked(api.saveChapterStudy).mockImplementation(async value => ({study: {...study, ...value, version: value.expected_version + 1}}));
});
it('restores goals and journal without model calls or automatic saves', async () => {
  render(<ChapterStudyDialog {...props} />);
  expect(await screen.findByDisplayValue('Explain variance')).toBeInTheDocument();
  expect(screen.getByText('Goal checkboxes are self-assessment, not verified mastery.')).toBeInTheDocument();
  expect(api.saveChapterStudy).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText('Discuss these goals'));
  expect(props.onDiscuss).toHaveBeenCalledWith('Variance\n- Explain variance\nDerive variance');
});
it('never claims saved until the matching server checkpoint is acknowledged', async () => {
  let finish!: (value: {study: api.ChapterStudy}) => void;
  vi.mocked(api.saveChapterStudy).mockImplementation(() => new Promise(resolve => {finish = resolve;}));
  render(<ChapterStudyDialog {...props} />); await screen.findByDisplayValue('Explain variance');
  fireEvent.change(screen.getByLabelText('Learning note'), {target: {value: 'Variance is nonnegative'}});
  const save = screen.getByText('Save chapter checkpoint');
  act(() => {fireEvent.click(save); fireEvent.click(save);});
  expect(api.saveChapterStudy).toHaveBeenCalledTimes(1);
  expect(screen.queryByText('Chapter saved. You can resume this learning task.')).not.toBeInTheDocument();
  await act(async () => finish({study: {...study, version: 2, note: 'Variance is nonnegative'}}));
  expect(screen.getByText('Chapter saved. You can resume this learning task.')).toBeInTheDocument();
  expect(api.saveChapterStudy).toHaveBeenCalledWith(expect.objectContaining({expected_version: 1, resume_locator: 58}), 'course-a');
});
it('retries a lost save acknowledgement with the same idempotency key and draft', async () => {
  vi.mocked(api.saveChapterStudy).mockRejectedValueOnce(new Error('offline'));
  render(<ChapterStudyDialog {...props} />); await screen.findByDisplayValue('Explain variance');
  fireEvent.change(screen.getByLabelText('Learning note'), {target: {value: 'my note'}});
  fireEvent.click(screen.getByText('Save chapter checkpoint')); await screen.findByRole('alert');
  expect(screen.getByDisplayValue('my note')).toBeInTheDocument();
  fireEvent.click(screen.getByText('Save chapter checkpoint'));
  await waitFor(() => expect(api.saveChapterStudy).toHaveBeenCalledTimes(2));
  expect(vi.mocked(api.saveChapterStudy).mock.calls[0][0]).toEqual(vi.mocked(api.saveChapterStudy).mock.calls[1][0]);
});
it('blocks editing after a failed restore instead of replacing saved goals with an empty plan', async () => {
  vi.mocked(api.lookupChapterStudy).mockRejectedValueOnce(new Error('offline'));
  render(<ChapterStudyDialog {...props} />); await screen.findByRole('alert');
  expect(screen.queryByText('Save chapter checkpoint')).not.toBeInTheDocument();
  fireEvent.click(screen.getByText('Reload saved version'));
  expect(await screen.findByDisplayValue('Explain variance')).toBeInTheDocument();
});
it('keeps conflicting edits recoverable after loading the newer server version', async () => {
  vi.mocked(api.saveChapterStudy).mockRejectedValueOnce(new api.ChapterStudyError(409));
  render(<ChapterStudyDialog {...props} />); await screen.findByDisplayValue('Explain variance');
  fireEvent.change(screen.getByLabelText('Learning note'), {target: {value: 'unsaved thought'}});
  fireEvent.click(screen.getByText('Save chapter checkpoint')); await screen.findByRole('alert');
  vi.mocked(api.getChapterStudy).mockResolvedValue({...journal(), study: {...study, version: 2}});
  fireEvent.click(screen.getByText('Reload saved version'));
  await screen.findByDisplayValue('Explain variance');
  fireEvent.click(screen.getByText('Keep editing'));
  expect(screen.getByDisplayValue('unsaved thought')).toBeInTheDocument();
  fireEvent.click(screen.getByText('Save chapter checkpoint'));
  await waitFor(() => expect(api.saveChapterStudy).toHaveBeenCalledTimes(2));
  expect(vi.mocked(api.saveChapterStudy).mock.calls[1][0].expected_version).toBe(2);
});
it('requires confirmation before discarding an unsaved goal edit', async () => {
  render(<ChapterStudyDialog {...props} />); await screen.findByDisplayValue('Explain variance');
  fireEvent.change(screen.getByLabelText('Goal 1'), {target: {value: 'new goal'}});
  fireEvent.click(screen.getByText('Close'));
  expect(screen.getByRole('alertdialog')).toBeInTheDocument(); expect(props.onClose).not.toHaveBeenCalled();
  fireEvent.click(screen.getByText('Keep editing'));
  expect(screen.getByDisplayValue('new goal')).toBeInTheDocument();
});
it('a later outline lookup cannot erase a chapter draft or change its source range', async () => {
  const view = render(<ChapterStudyDialog {...props} />); await screen.findByDisplayValue('Explain variance');
  fireEvent.change(screen.getByLabelText('Learning note'), {target: {value: 'still editing'}});
  view.rerender(<ChapterStudyDialog {...props} pageFrom={55} pageTo={60} />);
  expect(screen.getByDisplayValue('still editing')).toBeInTheDocument();
  fireEvent.click(screen.getByText('Save chapter checkpoint'));
  await waitFor(() => expect(api.saveChapterStudy).toHaveBeenCalled());
  expect(vi.mocked(api.saveChapterStudy).mock.calls[0][0]).toMatchObject({page_from: 51, page_to: 65});
});
it('keeps stale textbook records read-only', async () => {
  vi.mocked(api.getChapterStudy).mockResolvedValue({...journal(), study: {...study, resume_available: false}});
  render(<ChapterStudyDialog {...props} studyId={study.study_id} />);
  await screen.findByRole('alert');
  expect(screen.getByText('Save chapter checkpoint')).toBeDisabled();
  expect(screen.getByLabelText('Goal 1')).toBeDisabled();
});
it('resume links retain exact content scope, session, material and physical page', async () => {
  vi.mocked(api.listChapterStudies).mockResolvedValue({studies: [{...study, content_workspace_id: 'origin-course'}]});
  render(<ChapterResumeCard />);
  const link = await screen.findByRole('link', {name: 'Resume this task'});
  const url = new URL(link.getAttribute('href')!, 'http://local');
  expect(url.pathname).toBe('/learning/reading/collection/sessions/session_one');
  expect(Object.fromEntries(url.searchParams)).toMatchObject({dt_workspace: 'origin-course', material: 'probability', unit: '58', study: 'study_one'});
  expect(api.listChapterStudies).toHaveBeenCalledWith('', '', true);
});
it('resumption does not hide failure as an empty learning history', async () => {
  vi.mocked(api.listChapterStudies).mockRejectedValueOnce(new Error('offline'));
  render(<ChapterResumeCard />); await screen.findByRole('alert');
  fireEvent.click(screen.getByText('Retry'));
  expect(await screen.findByRole('link', {name: 'Resume this task'})).toBeInTheDocument();
});
it('actual answers open their saved question instead of changing self-assessed goals', async () => {
  vi.mocked(api.getChapterStudy).mockResolvedValue({...journal(), recorded_answers: [{entry_id: 7, result: 'incorrect', locator: 58}]});
  render(<ChapterStudyDialog {...props} />);
  const link = await screen.findByRole('link', {name: '#7 · incorrect'});
  expect(link.getAttribute('href')).toContain('question=7');
  expect(screen.getByLabelText('Self-check goal 1')).not.toBeChecked();
});
it('does not allow a study from another conversation to overwrite this one', async () => {
  vi.mocked(api.getChapterStudy).mockResolvedValue({...journal(), study: {...study, session_id: 'another'}});
  render(<ChapterStudyDialog {...props} studyId='foreign' />);
  await screen.findByRole('alert');
  expect(screen.queryByText('Save chapter checkpoint')).not.toBeInTheDocument();
});
