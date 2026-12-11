import React from 'react';
import {act,fireEvent,render,screen,waitFor} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import StudyDuration from '@/components/settings/StudyDuration';
import StudyDurationPlan from '@/components/settings/StudyDurationPlan';
import {DurationError,type DurationReport} from '@/lib/study-duration';
const mocks=vi.hoisted(()=>({get:vi.fn(),save:vi.fn(),principal:'user:one'}));
vi.mock('@/lib/study-duration',async original=>({...await original<object>(),getStudyDuration:(...a:unknown[])=>mocks.get(...a),saveDurationPlan:(...a:unknown[])=>mocks.save(...a)}));
vi.mock('react-i18next',()=>({useTranslation:()=>({t:(s:string)=>s,i18n:{language:'en'}})}));
vi.mock('@/lib/recovery-principal',()=>({recoveryPrincipal:()=>mocks.principal,RECOVERY_PRINCIPAL_CHANGED:'principal-change'}));
function fixture():DurationReport{return {schema_version:1,account_id:'one',generated_at:Date.now()/1000,valid_until:Date.now()/1000+60,context_revision:'e'.repeat(64),status:'ready',reasons:[],policy:{version:0,plan:null},default_target:{profile_id:'profile',model_id:'model'},targets:[{profile_id:'profile',model_id:'model',model:'test',name:'Saved model',profile_name:'Provider'}],capabilities:['immersive_reading','chat'],estimate:{hours_lower:'3.57',hours_upper:'33.34',hourly_cost_lower:'0.6',hourly_cost_upper:'2.8',currency:'CNY'},balance:{amount:'10',currency:'CNY',source:'manual_snapshot',observed_at:Date.now()/1000-10,expires_at:Date.now()/1000+100},remaining_funds:{lower:'9',upper:'10',spending_lower:'0',spending_upper:'1',priced_calls_since_observation:2},current_price:null,sample:{completed_tasks:3,minimum_required:3,cost_lower:'0.3',cost_upper:'0.7',failed_or_cancelled_tasks:1,failed_or_interrupted_calls:1,confidence:'preliminary'},lookback_days:30,minimum_samples:3};}
beforeEach(()=>{vi.clearAllMocks();mocks.principal='user:one';mocks.get.mockResolvedValue(fixture());});
afterEach(()=>vi.useRealTimers());

it('shows the observed interval and separates pace from model waiting time',async()=>{
  render(<StudyDuration/>);expect(await screen.findByText(/3.57 – 33.34/)).toBeVisible();
  expect(screen.getByText('Small sample: treat this as a preliminary range.')).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'Adjust estimate scope'}));
  expect(screen.getByText(/Uses a preset of 5–10 tasks per hour/)).toBeVisible();
});
it('shows all missing-evidence reasons without a fabricated zero or unlimited time',async()=>{
  mocks.get.mockResolvedValue({...fixture(),status:'insufficient_data',estimate:null,reasons:['balance_missing','price_expired','samples_insufficient']});
  render(<StudyDuration/>);await screen.findByText('More evidence is needed');
  expect(screen.getByText('At least three completed comparable tasks are needed.')).toBeVisible();
  expect(screen.getByText('The current price snapshot has expired.')).toBeVisible();
  expect(screen.queryByText(/hours of the selected activity/)).toBeNull();
});
it('keeps a 503 distinct from missing data and hides a previous interval after refresh failure',async()=>{
  render(<StudyDuration/>);await screen.findByText(/3.57 – 33.34/);
  mocks.get.mockRejectedValue(new DurationError(503));fireEvent.click(screen.getByRole('button',{name:'Recalculate study time'}));
  expect(await screen.findByRole('alert')).toHaveTextContent('could not be loaded');
  expect(screen.queryByText(/3.57 – 33.34/)).toBeNull();
});
it('removes a displayed interval when its evidence expires',async()=>{
  vi.useFakeTimers();render(<StudyDuration/>);await act(async()=>{});
  expect(screen.getByText(/3.57 – 33.34/)).toBeVisible();
  await act(async()=>vi.advanceTimersByTimeAsync(61000));
  expect(screen.queryByText(/3.57 – 33.34/)).toBeNull();
  expect(screen.getByText('This estimate needs refreshed evidence.')).toBeVisible();
});
it('discards a late response from the previous account',async()=>{
  let finish!:(value:DurationReport)=>void;mocks.get.mockImplementationOnce(()=>new Promise<DurationReport>(r=>{finish=r;}));
  render(<StudyDuration/>);mocks.principal='user:two';
  mocks.get.mockResolvedValue({...fixture(),account_id:'two',estimate:null,status:'insufficient_data',reasons:['balance_missing']});
  await act(async()=>window.dispatchEvent(new Event('principal-change')));
  await screen.findByText('More evidence is needed');await act(async()=>finish(fixture()));
  expect(screen.queryByText(/3.57 – 33.34/)).toBeNull();
});
it('keeps scope selection and reuses the request identity after an unconfirmed save',async()=>{
  const saved=vi.fn();render(<StudyDurationPlan data={fixture()} onSaved={saved} onReload={()=>{}} loading={false}/>);
  fireEvent.click(screen.getByRole('button',{name:'Adjust estimate scope'}));
  mocks.save.mockRejectedValueOnce(new DurationError(503));fireEvent.click(screen.getByRole('button',{name:'Apply estimate scope'}));await screen.findByRole('alert');
  const id=mocks.save.mock.calls[0][2];expect(screen.queryByLabelText('Tasks per hour, lower estimate')).toBeNull();
  mocks.save.mockResolvedValue({version:1,plan:{}});fireEvent.click(screen.getByRole('button',{name:'Apply estimate scope'}));
  await screen.findByText('Estimate scope saved.');expect(saved).toHaveBeenCalledOnce();expect(mocks.save.mock.calls[1][2]).toBe(id);expect(mocks.save.mock.calls[1][3]).toMatchObject({tasks_per_hour_min:'5',tasks_per_hour_max:'10'});
});
it('requires explicit comparison before rebasing a conflicting scope selection',async()=>{
  const data=fixture();const reload=vi.fn();const view=render(<StudyDurationPlan data={data} onSaved={()=>{}} onReload={reload} loading={false}/>);
  fireEvent.click(screen.getByRole('button',{name:'Adjust estimate scope'}));
  mocks.save.mockRejectedValue(new DurationError(409));fireEvent.click(screen.getByRole('button',{name:'Apply estimate scope'}));await screen.findByRole('alert');
  expect(reload).toHaveBeenCalledOnce();view.rerender(<StudyDurationPlan data={{...data,policy:{version:1,plan:null},context_revision:'f'.repeat(64)}} onSaved={()=>{}} onReload={reload} loading={false}/>);
  expect(screen.getByRole('button',{name:'Apply estimate scope'})).toBeDisabled();
  fireEvent.click(screen.getByRole('button',{name:'Use refreshed evidence'}));expect(screen.queryByLabelText('Tasks per hour, lower estimate')).toBeNull();
  mocks.save.mockResolvedValue({version:2,plan:{}});fireEvent.click(screen.getByRole('button',{name:'Apply estimate scope'}));await screen.findByText('Estimate scope saved.');
  expect(mocks.save.mock.calls[1][0]).toBe(1);expect(mocks.save.mock.calls[1][1]).toBe('f'.repeat(64));
});
