import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, it, vi } from 'vitest';
import LearningOutcomes from '@/components/learning/outcomes/LearningOutcomes';

const fixture = vi.hoisted(() => ({ request: vi.fn(), materials: vi.fn(), t: (key: string) => key, search: new URLSearchParams(), download: vi.fn() }));
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: fixture.t, i18n: { language: 'zh' } }) }));
vi.mock('next/navigation', () => ({ useSearchParams: () => fixture.search, useRouter: () => ({ push: vi.fn(), replace: vi.fn() }) }));
vi.mock('@/components/learning/LearningShell', () => ({ LearningShell: ({ children }: { children: React.ReactNode }) => <div>{children}</div> }));
vi.mock('@/components/common/MarkdownRenderer', () => ({ default: ({ content }: { content: string }) => <div>{content}</div> }));
vi.mock('@/lib/workspace-scope', () => ({ activeWorkspaceId: () => 'scope-a', scopedUrl: (path: string) => path }));
vi.mock('@/lib/recovery-principal', () => ({ recoveryPrincipal: () => 'owner-a' }));
vi.mock('@/shared/api/client', () => ({ requestJson: fixture.materials }));
vi.mock('@/lib/learning-outcomes-api', async () => ({ ...(await vi.importActual('@/lib/learning-outcomes-api')), outcomeRequest: fixture.request, downloadOutcome: fixture.download }));

const book = { material_id: 'book-a', title: '概率统计', revision: 2, unit_count: 100 };
const row = { id: 'record-a', revision: 1, kind: 'note', title: 'Existing output', body: 'Original explanation', prompt: '', sources: [], updated_at: 1 };
beforeEach(() => {
  vi.clearAllMocks(); localStorage.clear(); fixture.search = new URLSearchParams();
  fixture.materials.mockResolvedValue([book]);
  fixture.request.mockImplementation(async (_scope, path, method, body) => {
    if (!path && method === 'GET') return [];
    if (path === '/comparisons') return [];
    if (!path && method === 'POST') return { ...row, ...body };
    if (path === '/record-a') return row;
    return [];
  });
});

it('requires confirmation, saves without a comparison request, and suppresses double clicks', async () => {
  render(<LearningOutcomes />);
  await waitFor(() => expect(fixture.materials).toHaveBeenCalled());
  fireEvent.change(screen.getByLabelText('outputs.name'), { target: { value: 'Normal distribution' } });
  fireEvent.change(screen.getByLabelText('outputs.explanation'), { target: { value: 'Reviewed conditions' } });
  expect(screen.getByRole('button', { name: 'outputs.save' })).toBeDisabled();
  fireEvent.click(screen.getByLabelText('outputs.confirm'));
  const save = screen.getByRole('button', { name: 'outputs.save' });
  fireEvent.click(save); fireEvent.click(save);
  await screen.findByText('outputs.saved');
  const posts = fixture.request.mock.calls.filter(call => call[2] === 'POST');
  expect(posts).toHaveLength(1); expect(posts[0][1]).toBe('');
  expect(posts[0][3]).toEqual(expect.objectContaining({ confirmed: true, body: 'Reviewed conditions' }));
});

it('persists the last keystroke on leaving and restores it in the same account and workspace', async () => {
  const initial = render(<LearningOutcomes />);
  fireEvent.change(screen.getByLabelText('outputs.name'), { target: { value: 'Unsent note' } });
  fireEvent.change(screen.getByLabelText('outputs.explanation'), { target: { value: 'Last keystroke preserved' } });
  initial.unmount();
  render(<LearningOutcomes />);
  await waitFor(() => expect(screen.getByLabelText('outputs.explanation')).toHaveValue('Last keystroke preserved'));
  expect(fixture.request.mock.calls.some(call => call[2] === 'POST')).toBe(false);
});

it('retains a new draft when opening a saved output and returning', async () => {
  fixture.request.mockImplementation(async (_scope, path, method) => !path && method === 'GET' ? [row] : path === '/record-a' ? row : []);
  render(<LearningOutcomes />);
  fireEvent.change(screen.getByLabelText('outputs.name'), { target: { value: 'My draft' } });
  fireEvent.change(screen.getByLabelText('outputs.explanation'), { target: { value: 'Do not replace with the saved note' } });
  fireEvent.click(await screen.findByRole('button', { name: /Existing output/ }));
  await screen.findByText('Original explanation');
  fireEvent.click(screen.getByRole('button', { name: 'outputs.new' }));
  expect(screen.getByLabelText('outputs.explanation')).toHaveValue('Do not replace with the saved note');
});

it('surfaces a loading error and does not mislabel it as an empty library', async () => {
  fixture.materials.mockRejectedValue(new Error('offline'));
  render(<LearningOutcomes />);
  expect(await screen.findByRole('alert')).toHaveTextContent('outputs.loadError');
  expect(screen.queryByText('outputs.empty')).not.toBeInTheDocument();
  expect(fixture.request.mock.calls.some(call => call[2] === 'POST')).toBe(false);
});

it('opens an interrupted comparison without sending a new model request', async () => {
  const job = { id: 'job-a', state: 'interrupted', topic: 'Compare definitions', sources: [], locale: 'zh' };
  fixture.request.mockImplementation(async (_scope, path) => path === '/comparisons' ? [job] : path === '/comparisons/job-a' ? job : []);
  render(<LearningOutcomes />);
  fireEvent.click(await screen.findByText('outputs.recentComparisons'));
  fireEvent.click(await screen.findByRole('button', { name: /Compare definitions/ }));
  expect(await screen.findByRole('button', { name: 'outputs.retryModel' })).toBeEnabled();
  expect(fixture.request.mock.calls.some(call => call[2] === 'POST')).toBe(false);
});

it.each(['new', 'edit'])('locks %s draft fields and navigation until the submitted snapshot is saved', async kind => {
  let finish!: (value: unknown) => void;
  fixture.request.mockImplementation(async (_scope, path, method, body) => {
    if (!path && method === 'GET') return [row];
    if (path === '/comparisons') return [];
    if (method === 'POST' || method === 'PUT') return new Promise(resolve => { finish = resolve; });
    return { ...row, ...body };
  });
  render(<LearningOutcomes />);
  if (kind === 'edit') {
    fireEvent.click(await screen.findByRole('button', { name: /Existing output/ }));
    fireEvent.click(await screen.findByRole('button', { name: 'outputs.edit' }));
  }
  fireEvent.change(screen.getByLabelText('outputs.name'), { target: { value: 'Submitted title' } });
  const body = screen.getByLabelText('outputs.explanation');
  fireEvent.change(body, { target: { value: 'Submitted explanation' } });
  if (kind === 'new') fireEvent.click(screen.getByLabelText('outputs.confirm'));
  fireEvent.click(screen.getByRole('button', { name: 'outputs.save' }));
  expect(body).toBeDisabled();
  expect(screen.getByLabelText('outputs.name')).toBeDisabled();
  expect(screen.getByRole('button', { name: 'outputs.compare' })).toBeDisabled();
  if (kind === 'edit') expect(screen.getByRole('button', { name: 'Cancel' })).toBeDisabled();
  await userEvent.type(body, ' late edit');
  expect(body).toHaveValue('Submitted explanation');
  await act(async () => finish({ ...row, title: 'Submitted title', body: 'Submitted explanation' }));
  expect(await screen.findByText('outputs.saved')).toBeInTheDocument();
  expect(fixture.request.mock.calls.filter(call => ['POST', 'PUT'].includes(call[2]))).toHaveLength(1);
});

it('recovers an edited imported answer on reload without fetching or overwriting it', async () => {
  fixture.search = new URLSearchParams('answer_session=session-a');
  fixture.request.mockImplementation(async (_scope, path) => path === '/from-session/session-a' ? { title: 'Original', body: 'Original explanation', session_id: 'session-a', message_id: '42' } : []);
  const first = render(<LearningOutcomes />);
  await waitFor(() => expect(screen.getByLabelText('outputs.explanation')).toHaveValue('Original explanation'));
  fireEvent.change(screen.getByLabelText('outputs.explanation'), { target: { value: 'My corrected explanation' } });
  first.unmount();
  const importsBefore = fixture.request.mock.calls.filter(call => call[1] === '/from-session/session-a').length;
  render(<LearningOutcomes />);
  await waitFor(() => expect(screen.getByLabelText('outputs.explanation')).toHaveValue('My corrected explanation'));
  expect(fixture.request.mock.calls.filter(call => call[1] === '/from-session/session-a')).toHaveLength(importsBefore);
  expect(JSON.parse(localStorage.getItem('deeptutor.outcomeDraft.v1.owner-a:scope-a')!)).toEqual(expect.objectContaining({ body: 'My corrected explanation', session_id: 'session-a', message_id: '42' }));
});

it('prevents editing during import and ignores a late response from the previous answer URL', async () => {
  const imports: Record<string, (value: unknown) => void> = {};
  fixture.search = new URLSearchParams('answer_session=session-a');
  fixture.request.mockImplementation(async (_scope, path) => path.startsWith('/from-session/') ? new Promise(resolve => { imports[path] = resolve; }) : []);
  const view = render(<LearningOutcomes />);
  expect(screen.getByLabelText('outputs.explanation')).toBeDisabled();
  await userEvent.type(screen.getByLabelText('outputs.explanation'), 'Cannot overwrite me');
  expect(screen.getByLabelText('outputs.explanation')).toHaveValue('');
  expect(localStorage.getItem('deeptutor.outcomeDraft.v1.owner-a:scope-a')).toBeNull();
  fixture.search = new URLSearchParams('answer_session=session-b');
  view.rerender(<LearningOutcomes />);
  await act(async () => imports['/from-session/session-b']({ title: 'B', body: 'B explanation', session_id: 'session-b', message_id: '8' }));
  fireEvent.change(screen.getByLabelText('outputs.explanation'), { target: { value: 'Edited B' } });
  await act(async () => imports['/from-session/session-a']({ title: 'A', body: 'Stale A explanation', session_id: 'session-a', message_id: '9' }));
  expect(screen.getByLabelText('outputs.explanation')).toHaveValue('Edited B');
});

it('preserves an unfinished note when a comparison is confirmed and saved', async () => {
  const job = { id: 'job-a', state: 'completed', topic: 'Compared definitions', sources: [], locale: 'zh', result: { points: [], gaps: 'Only the selected sources were compared' } };
  fixture.request.mockImplementation(async (_scope, path, method, body) => {
    if (path === '/comparisons') return [job];
    if (path === '/comparisons/job-a') return job;
    if (!path && method === 'POST') return { ...row, ...body, body: 'Saved comparison' };
    return [];
  });
  render(<LearningOutcomes />);
  fireEvent.change(screen.getByLabelText('outputs.name'), { target: { value: 'Unfinished note' } });
  fireEvent.change(screen.getByLabelText('outputs.explanation'), { target: { value: 'Keep this separate draft' } });
  fireEvent.click(await screen.findByText('outputs.recentComparisons'));
  fireEvent.click(await screen.findByRole('button', { name: /Compared definitions/ }));
  await screen.findByText('Only the selected sources were compared');
  fireEvent.click(await screen.findByLabelText('outputs.confirm'));
  await waitFor(() => expect(screen.getByRole('button', { name: 'outputs.saveComparison' })).toBeEnabled());
  fireEvent.click(screen.getByRole('button', { name: 'outputs.saveComparison' }));
  await screen.findByText('outputs.saved');
  fireEvent.click(screen.getByRole('button', { name: 'outputs.new' }));
  expect(screen.getByLabelText('outputs.name')).toHaveValue('Unfinished note');
  expect(screen.getByLabelText('outputs.explanation')).toHaveValue('Keep this separate draft');
  expect(fixture.request.mock.calls.filter(call => call[2] === 'POST')).toHaveLength(1);
});
