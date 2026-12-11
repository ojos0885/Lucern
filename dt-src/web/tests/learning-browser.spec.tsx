import React from 'react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import {cleanup,fireEvent,render,screen,waitFor} from '@testing-library/react';
import LearningBrowserPage from '@/components/reading/library/LearningBrowser';
const mocks=vi.hoisted(()=>({push:vi.fn(),command:vi.fn(),importVideo:vi.fn()}));
vi.mock('next/navigation',()=>({useRouter:()=>({push:mocks.push}),useSearchParams:()=>new URLSearchParams()}));
vi.mock('@/lib/reading-workspace-api',()=>({openVideoStudy:mocks.importVideo,videoStudyLookup:async()=>({saved:false})}));
vi.mock('@/hooks/useVideoLearningText',()=>({useVideoLearningText:()=>((key:string)=>key)}));
const current={url:'https://www.youtube.com/watch?v=JGeTcRfKgBo',title:'课程',loading:false,canGoBack:false,canGoForward:false,error:'',network:'direct',video:{url:'https://www.youtube.com/watch?v=JGeTcRfKgBo',seconds:0}};
beforeEach(()=>{vi.clearAllMocks();vi.stubGlobal('ResizeObserver',class{observe(){}disconnect(){}});mocks.command.mockImplementation(async(action:string)=>action==='capture'?{ok:true,video:{...current.video,seconds:125,title:'课程'}}:{ok:true,state:current});window.learningBrowser={command:mocks.command,onState:()=>()=>{}};mocks.importVideo.mockResolvedValue({material_id:'abc',workspace_id:'rw_123',session_id:'',resumed:false});});
afterEach(()=>{cleanup();delete window.learningBrowser;vi.unstubAllGlobals();});
it('imports the selected episode once and transfers playback time to reading',async()=>{
  render(<LearningBrowserPage/>);await waitFor(()=>expect(screen.getByRole('button',{name:'browser_learn'})).toBeEnabled());
  fireEvent.click(screen.getByRole('button',{name:'browser_learn'}));fireEvent.click(screen.getByRole('button',{name:'browser_learn'}));
  await waitFor(()=>expect(mocks.push).toHaveBeenCalledWith('/learning/reading/rw_123?material=abc&videoStart=125'));
  expect(mocks.importVideo).toHaveBeenCalledTimes(1);expect(mocks.importVideo).toHaveBeenCalledWith(current.url,'课程');
});
it('keeps the browser and offers a retry if material import fails',async()=>{
  mocks.importVideo.mockRejectedValue(new Error('offline'));render(<LearningBrowserPage/>);await waitFor(()=>expect(screen.getByRole('button',{name:'browser_learn'})).toBeEnabled());fireEvent.click(screen.getByRole('button',{name:'browser_learn'}));
  expect(await screen.findByRole('alert')).toHaveTextContent('browser_import_failed');expect(mocks.push).not.toHaveBeenCalled();
});
it('explains the web fallback without pretending a native browser exists',async()=>{
  delete window.learningBrowser;render(<LearningBrowserPage/>);expect(await screen.findByText('browser_desktop_only')).toBeVisible();expect(screen.getByRole('button',{name:'browser_learn'})).toBeDisabled();expect(mocks.command).not.toHaveBeenCalled();
});

it('resumes the same saved conversation and leaves the saved position in control', async () => {
  mocks.importVideo.mockResolvedValueOnce({material_id:'abc',workspace_id:'rw_123',session_id:'lesson',resumed:true});
  render(<LearningBrowserPage/>);
  const action=screen.getByRole('button',{name:'browser_learn'});
  await waitFor(()=>expect(action).toBeEnabled());
  fireEvent.click(action);
  await waitFor(()=>expect(mocks.push).toHaveBeenCalledWith('/learning/reading/rw_123/sessions/lesson?material=abc'));
});
