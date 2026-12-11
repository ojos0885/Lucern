import { act, fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { QuizReferenceGate } from '@/components/quiz/QuizReferenceGate';
import { getPracticeHintState, getPracticeReference } from '@/lib/practice-api';
import { initI18n } from '@/i18n/init';
vi.mock('@/lib/practice-api', () => ({getPracticeHintState: vi.fn(), getPracticeReference: vi.fn()}));
initI18n('en');
const state = {hint_level_used: 0, hint_used_at: null, answer_revealed: false, answer_revealed_at: null, requests: 0, hints: {}};
beforeEach(() => {vi.clearAllMocks();vi.mocked(getPracticeHintState).mockResolvedValue(state);vi.mocked(getPracticeReference).mockResolvedValue({correct_answer:'A',explanation:'Because'});});
it('keeps reference text hidden until an explicit reveal has been persisted', async () => {
  let done!: (value: Awaited<ReturnType<typeof getPracticeReference>>) => void;
  vi.mocked(getPracticeReference).mockImplementation(() => new Promise(resolve => {done=resolve}));
  render(<QuizReferenceGate entryId={7} workspaceId='course'><p>Secret answer</p></QuizReferenceGate>);
  const button=await screen.findByRole('button',{name:'Show the full solution'});
  expect(screen.queryByText('Secret answer')).not.toBeInTheDocument();
  act(() => {fireEvent.click(button);fireEvent.click(button);});
  expect(getPracticeReference).toHaveBeenCalledTimes(1);
  expect(getPracticeReference).toHaveBeenCalledWith(7,'course');
  expect(screen.queryByText('Secret answer')).not.toBeInTheDocument();
  await act(async () => done({correct_answer:'A',explanation:'Because'}));
  expect(screen.getByText('Secret answer')).toBeInTheDocument();
});
it('restores an already revealed reference without recording another reveal', async () => {
  vi.mocked(getPracticeHintState).mockResolvedValue({...state,answer_revealed:true});
  render(<QuizReferenceGate entryId={7} workspaceId='course'>Secret answer</QuizReferenceGate>);
  await screen.findByText('Secret answer');expect(getPracticeReference).not.toHaveBeenCalled();
});
it('an unavailable reveal receipt does not expose the answer', async () => {
  vi.mocked(getPracticeReference).mockRejectedValueOnce(new Error('offline'));
  render(<QuizReferenceGate entryId={7} workspaceId='course'>Secret answer</QuizReferenceGate>);
  fireEvent.click(await screen.findByRole('button',{name:'Show the full solution'}));
  await screen.findByRole('alert');expect(screen.queryByText('Secret answer')).not.toBeInTheDocument();
});
