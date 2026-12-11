import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import AddLearningTask from '@/components/tasks/AddLearningTask';
import {safeLearningHref,taskSourceNote,taskLearningLinks} from '@/lib/task-learning-links';
import {createTaskCard,getTaskBoard,linkSessionTasks,DEFAULT_TASK_COLORS,type TaskBoard,type TaskCard} from '@/lib/task-board-api';
import {updateRecoveryPrincipal} from '@/lib/recovery-principal';
import {initI18n} from '@/i18n/init';
vi.mock('next/navigation',()=>({useSearchParams:()=>new URLSearchParams(window.location.search)}));
vi.mock('@/components/common/PickerShell',()=>({default:({children}:{children:React.ReactNode})=><div role="dialog">{children}</div>}));
vi.mock('@/lib/task-board-api',async original=>({...await original<typeof import('@/lib/task-board-api')>(),createTaskCard:vi.fn(),getTaskBoard:vi.fn(),linkSessionTasks:vi.fn()}));
initI18n('en');
const empty:TaskBoard={cards:[],colors:DEFAULT_TASK_COLORS,session_links:[],revision:0};
function card(title:string,note:string):TaskCard{return {id:'new',title,note,status:'todo',archived:false,created_at:'',updated_at:'',due_date:null,workspace_id:'study'}}
beforeEach(()=>{vi.clearAllMocks();window.history.replaceState({},'','/reading/book/sessions/s1?unit=58&dt_workspace=study');act(()=>updateRecoveryPrincipal(null));vi.mocked(getTaskBoard).mockResolvedValue(empty);});
afterEach(()=>{window.history.replaceState({},'','/');act(()=>updateRecoveryPrincipal(null));});
it('retains a book/session/page return target without retaining unrelated query data',()=>{
 const path='/reading/book/sessions/s1?unit=58&course=stats&session=s1&from=chat&token=secret&dt_workspace=study';
 const safe=safeLearningHref(path)!;expect(safe).toContain('unit=58');expect(safe).toContain('session=s1');expect(safe).not.toContain('secret');
 expect(taskLearningLinks(taskSourceNote('Return to source',path))).toEqual([{label:'Return to source',href:safe}]);
 for(const path of ['//evil.test','/reading/../../settings','javascript:alert(1)','/reading/\\evil'])expect(safeLearningHref(path)).toBeNull();
});
it('saves a source link into the existing scoped board without a model call',async()=>{
 vi.mocked(createTaskCard).mockImplementation(async(title,options)=>({...empty,cards:[card(title,options?.note??'')]}));
 render(<AddLearningTask onClose={vi.fn()}/>);fireEvent.change(screen.getByRole('textbox',{name:'Task title'}),{target:{value:'Review normal distributions'}});fireEvent.click(screen.getByRole('button',{name:'Add'}));
 expect(await screen.findByText('Task saved. Return to this learning content from the board.')).toBeInTheDocument();
 expect(createTaskCard).toHaveBeenCalledWith('Review normal distributions',expect.objectContaining({note:expect.stringContaining('/reading/book/sessions/s1?unit=58')}),'study');
 expect(screen.getByRole('link',{name:'Open board'})).toHaveAttribute('href','/kanban?dt_workspace=study');
});
it('checks an ambiguous save without repeating its POST',async()=>{
 let saved:TaskCard;vi.mocked(createTaskCard).mockImplementation(async(title,options)=>{saved=card(title,options?.note??'');throw Error('lost response')});
 render(<AddLearningTask onClose={vi.fn()}/>);fireEvent.change(screen.getByRole('textbox',{name:'Task title'}),{target:{value:'Review variance'}});fireEvent.click(screen.getByRole('button',{name:'Add'}));
 await screen.findByRole('alert');expect(screen.queryByRole('button',{name:'Add'})).toBeNull();
 vi.mocked(getTaskBoard).mockResolvedValue({...empty,cards:[saved!]});fireEvent.click(screen.getByRole('button',{name:'Check save result'}));
 await screen.findByText('Task saved. Return to this learning content from the board.');expect(createTaskCard).toHaveBeenCalledTimes(1);
});
it('links a conversation while preserving its other task links',async()=>{
 window.history.replaceState({},'','/chat/session-one?dt_workspace=study');
 vi.mocked(getTaskBoard).mockResolvedValue({...empty,session_links:[{workspace_id:'study',session_id:'session-one',task_ids:['old'],status_link_enabled:true}]});
 vi.mocked(createTaskCard).mockImplementation(async(title,options)=>({...empty,cards:[card(title,options?.note??'')]}));
 vi.mocked(linkSessionTasks).mockResolvedValue(empty);
 render(<AddLearningTask onClose={vi.fn()}/>);fireEvent.change(screen.getByRole('textbox',{name:'Task title'}),{target:{value:'Continue question'}});fireEvent.click(screen.getByRole('button',{name:'Add'}));
 await waitFor(()=>expect(linkSessionTasks).toHaveBeenCalledWith('session-one','study',['old','new']));
});
it('does not post a task after an account change during the pre-save read',async()=>{
 let finish!:(board:TaskBoard)=>void;vi.mocked(getTaskBoard).mockImplementation(()=>new Promise(resolve=>{finish=resolve}));
 render(<AddLearningTask onClose={vi.fn()}/>);fireEvent.change(screen.getByRole('textbox',{name:'Task title'}),{target:{value:'Private task'}});fireEvent.click(screen.getByRole('button',{name:'Add'}));
 act(()=>updateRecoveryPrincipal({enabled:true,authenticated:true,user_id:'other'}));await act(async()=>finish(empty));expect(createTaskCard).not.toHaveBeenCalled();
});

it('opens the exact video, revision and cue from a task card', () => {
  const base = '/learning/reading/collection';
  const link = base + '?material=video&rev=2&dt_workspace=&at=138&cue=7';
  expect(taskLearningLinks('[回看片段](' + link + ')')).toEqual([{label:'回看片段', href:link}]);
  expect(safeLearningHref(link.replace('at=138','at=138.125'))).toContain('at=138.125&cue=7');
  expect(safeLearningHref(link.replace('at=138','at=NaN'))).toBe(base + '?material=video&rev=2&dt_workspace=');
  expect(safeLearningHref(link + '&at=999')).toBe(base + '?material=video&rev=2&dt_workspace=');
  expect(safeLearningHref(link.replace(base,'/partners'))).toBe('/partners?dt_workspace=');
});
