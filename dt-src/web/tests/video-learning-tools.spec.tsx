import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { VideoLearningTools } from '@/components/reading/workspace/VideoLearningTools';
const mock = vi.hoisted(() => ({ request: vi.fn(), refresh: vi.fn() }));
const stableT = (key: string, opts?: { defaultValue?: string }) => opts?.defaultValue ?? key;
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: stableT, i18n: {language: 'zh'} }) }));
vi.mock('@/components/reading/ReaderPane', () => ({READER_ASK_EVENT: 'reader-ask-test'}));
vi.mock('@/lib/video-transcription-api', () => ({
  TRANSCRIPTION_ACTIVE: new Set(['queued','downloading_audio','downloading_model','loading_model','transcribing','saving']),
  videoTranscriptionRequest: mock.request,
}));
const ready = {job: null, model_ready: true, dependencies_ready: true, download_bytes: 486212372, revision: 1};
const rows = [{locator:1,title:'0:01',text:'条件概率的定义',sourceHref:'#t=1'}];
beforeEach(() => {mock.request.mockReset().mockResolvedValue(ready); mock.refresh.mockReset().mockResolvedValue(undefined);});
vi.mock("@/features/chat/ChatStateAdapter", () => ({useChatStateAdapter:()=>({state:{isStreaming:false}})}));
function show(unavailable=false) { return render(<VideoLearningTools materialId="abcdef0123456789" revision={1} transcript={unavailable?[]:rows} unavailable={unavailable} onRefresh={mock.refresh}/>); }
it('ignores a completed transcription from a previous material, even when the request resolves after abort', async () => {
  let complete!: (value: unknown) => void;
  mock.request.mockImplementationOnce(() => new Promise(resolve => { complete = resolve; }));
  const view = show();
  const originalSignal = mock.request.mock.calls[0][4] as AbortSignal;
  expect(originalSignal.aborted).toBe(false);
  view.rerender(
    <VideoLearningTools materialId="other" revision={1} transcript={rows} unavailable={false} onRefresh={mock.refresh} />,
  );
  expect(originalSignal.aborted).toBe(true);
  await act(async () => {
    complete({ ...ready, job: { id: 'old', state: 'completed', applied_revision: 2 } });
  });
  expect(mock.refresh).not.toHaveBeenCalled();
  expect(mock.request).toHaveBeenCalledTimes(2);
  view.unmount();
  expect(mock.request.mock.calls[1][4].aborted).toBe(true);
});

it('requires actual subtitles before any model action', async () => {
  show(true);
  await waitFor(() => expect(mock.request).toHaveBeenCalled());
  expect(screen.getByRole('button',{name:'提取要点'})).toBeDisabled();
  expect(screen.getByRole('button',{name:'整理成文'})).toBeDisabled();
  fireEvent.click(screen.getByRole('button',{name:'字幕与转录'}));
  expect(screen.getByRole('button',{name:'本地转录'})).toBeEnabled();
  expect(screen.getByText(/不消耗模型 API/)).toBeVisible();
});
it('requests transcription only after explicit action with a revision', async () => {
  mock.request.mockImplementation(async (_id,path,method) => method==='POST' ? {...ready,job:{id:'job',state:'queued',warnings:[],completed:0,total:null,unit:'seconds'}} : ready);
  show(true);fireEvent.click(screen.getByRole('button',{name:'字幕与转录'}));
  await waitFor(() => expect(screen.getByRole('button',{name:'本地转录'})).toBeEnabled());
  fireEvent.click(screen.getByRole('button',{name:'本地转录'}));
  await waitFor(() => expect(mock.request).toHaveBeenCalledWith('abcdef0123456789','local-transcription','POST',{base_revision:1,language:'zh'}));
});
it('does not turn an unavailable status into a successful empty state', async () => {
  mock.request.mockRejectedValue(new Error('network'));show();
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('暂时无法读取转录进度'));
});
it('sends the action type with a short visible label', async () => {
  let detail: {quote:string;prompt:string;videoTask:string}|undefined;
  const listen=(event:Event)=>{detail=(event as CustomEvent).detail;};
  window.addEventListener('reader-ask-test',listen);show();
  await act(async()=>{});
  fireEvent.click(screen.getByRole('button',{name:'整理成文'}));
  expect(detail?.quote).toBe(rows[0].text);expect(detail?.prompt).toBe('整理成文');
  expect(detail?.videoTask).toBe('article');window.removeEventListener('reader-ask-test',listen);
});
