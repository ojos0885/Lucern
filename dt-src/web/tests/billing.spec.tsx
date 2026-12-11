import React from 'react';
import {act,fireEvent,render,screen,waitFor,within} from '@testing-library/react';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import LearningBilling from '@/components/settings/LearningBilling';
import BillingPolicyEditor from '@/components/settings/BillingPolicyEditor';
import BillingBudgetNotifier from '@/components/common/BillingBudgetNotifier';
import {BillingError,type BillReport} from '@/lib/billing';

const mocks=vi.hoisted(()=>({bill:vi.fn(),policy:vi.fn(),budget:vi.fn(),save:vi.fn(),price:vi.fn(),notify:vi.fn(),push:vi.fn(),auth:vi.fn(),path:'/chat',principal:'user:one',admin:true}));
vi.mock('@/lib/billing',async original=>({...await original<object>(),fetchBill:(...a:unknown[])=>mocks.bill(...a),fetchBillingPolicy:(...a:unknown[])=>mocks.policy(...a),fetchBudgetStatus:(...a:unknown[])=>mocks.budget(...a),saveBudget:(...a:unknown[])=>mocks.save(...a),savePrice:(...a:unknown[])=>mocks.price(...a)}));
vi.mock('react-i18next',()=>({useTranslation:()=>({t:(s:string)=>s,i18n:{language:'en'}})}));
vi.mock('@/lib/auth',()=>({fetchAuthStatus:()=>mocks.auth()}));
vi.mock('@/hooks/useModelSetupAccess',()=>({useModelSetupAccess:()=>({owner:mocks.principal,admin:mocks.admin})}));
vi.mock('@/lib/notifications',()=>({notify:(...a:unknown[])=>mocks.notify(...a),dismissNotification:vi.fn()}));
vi.mock('@/lib/recovery-principal',()=>({recoveryPrincipal:()=>mocks.principal,RECOVERY_PRINCIPAL_CHANGED:'principal-change'}));
vi.mock('next/navigation',()=>({usePathname:()=>mocks.path,useRouter:()=>({push:mocks.push})}));
const policy={version:0,prices:[],budget:null,builtin_prices:[]};
function fixture(month='2026-11'):BillReport{return {schema_version:1,month,timezone:'UTC',summary:{total_calls:2,total_tokens:123,unknown_cost_calls:1,pending_calls:0,estimated_usage_calls:0,currencies:[{currency:'CNY',lower:'0.01016',upper:'0.02032',priced_calls:1}]},groups:[],rows:[{call_id:'one',started_at:1794000000,session_id:'session',turn_id:'turn',operation_id:'op',task_kind:'reading',model:'test-model',provider_id:'connection:one',material_id:'book',status:'failed',usage_basis:'reported',tokens:{total_tokens:123},cost:null,cost_state:'unknown',cost_reason:'historical_price_unknown',price_snapshot:null}],offset:0,limit:50,has_more:false,filters:{model:['test-model']}};}
beforeEach(()=>{
  vi.clearAllMocks();mocks.path='/chat';mocks.principal='user:one';mocks.admin=true;
  mocks.bill.mockResolvedValue(fixture());mocks.policy.mockResolvedValue(policy);mocks.budget.mockResolvedValue({status:'not_configured',version:0,budget:null});
  mocks.auth.mockResolvedValue({enabled:true,authenticated:true,role:'admin',user_id:'one'});
});
afterEach(()=>vi.useRealTimers());

it('shows money as an estimate and historical unknowns without a fabricated zero',async()=>{
  render(<LearningBilling/>);await screen.findByText(/CNY 0.01016/);
  expect(screen.getByText('Historical price unknown')).toBeVisible();
  expect(screen.getByText('Call failed')).toBeVisible();
  expect(screen.getByText(/not provider-confirmed charges/)).toBeVisible();
});
it('keeps a loading failure distinct from an empty bill',async()=>{
  mocks.bill.mockRejectedValue(new BillingError(503));render(<LearningBilling/>);
  expect(await screen.findByRole('alert')).toHaveTextContent('could not be loaded');
  expect(screen.queryByText('No durable call records in this period.')).toBeNull();
});
it('shows a learner the account bill without requesting administrator policy',async()=>{
  mocks.admin=false;
  render(<LearningBilling/>);
  expect(await screen.findByText('test-model',{selector:'td'})).toBeVisible();
  expect(mocks.policy).not.toHaveBeenCalled();
  expect(screen.queryByRole('button',{name:'Set monthly budget reminder'})).toBeNull();
  expect(screen.getByRole('button',{name:'Export filtered bill (JSON)'})).toBeEnabled();
});
it('ignores a late response for a previously selected month',async()=>{
  let finish!:(v:BillReport)=>void;mocks.bill.mockImplementationOnce(()=>new Promise<BillReport>(r=>{finish=r;}));
  render(<LearningBilling/>);
  fireEvent.change(screen.getByLabelText('Billing month'),{target:{value:'2026-10'}});
  await screen.findByText('test-model',{selector:'td'});
  await act(async()=>finish({...fixture(),rows:[{...fixture().rows[0],model:'obsolete'}]}));
  expect(screen.queryByText('obsolete')).toBeNull();
});
it('retains budget input after a failed save and retries with the same request id',async()=>{
  const saved=vi.fn();render(<BillingPolicyEditor policy={policy} onSaved={saved}/>);
  fireEvent.click(screen.getByRole('button',{name:'Set monthly budget reminder'}));
  fireEvent.change(screen.getByLabelText('Monthly budget'),{target:{value:'25'}});
  mocks.save.mockRejectedValueOnce(new BillingError(503));
  fireEvent.click(screen.getByRole('button',{name:'Save billing settings'}));await screen.findByRole('alert');
  expect(screen.getByLabelText('Monthly budget')).toHaveValue('25');const id=mocks.save.mock.calls[0][1];
  mocks.save.mockResolvedValue({...policy,version:1});fireEvent.click(screen.getByRole('button',{name:'Save billing settings'}));
  await screen.findByText('Billing settings saved and confirmed.');expect(mocks.save.mock.calls[1][1]).toBe(id);expect(saved).toHaveBeenCalledOnce();
});
it('requires explicit comparison before rebasing a conflicting budget draft',async()=>{
  const view=render(<BillingPolicyEditor policy={policy} onSaved={()=>{}}/>);
  fireEvent.click(screen.getByRole('button',{name:'Set monthly budget reminder'}));fireEvent.change(screen.getByLabelText('Monthly budget'),{target:{value:'25'}});
  mocks.save.mockRejectedValue(new BillingError(409));fireEvent.click(screen.getByRole('button',{name:'Save billing settings'}));await screen.findByRole('alert');
  view.rerender(<BillingPolicyEditor policy={{...policy,version:1}} onSaved={()=>{}}/>);
  expect(screen.getByLabelText('Monthly budget')).toHaveValue('25');
  fireEvent.click(screen.getByRole('button',{name:'Use loaded billing version'}));
  mocks.save.mockResolvedValue({...policy,version:2});fireEvent.click(screen.getByRole('button',{name:'Save billing settings'}));
  await screen.findByText('Billing settings saved and confirmed.');expect(mocks.save.mock.calls[1][0]).toBe(1);
});
it('emits one reminder per threshold and suppresses another-account and unknown statuses',async()=>{
  mocks.budget.mockResolvedValue({status:'possibly_exceeded',account_id:'one',month:'2026-11',version:1});
  const view=render(<BillingBudgetNotifier/>);await waitFor(()=>expect(mocks.notify).toHaveBeenCalledOnce());
  window.dispatchEvent(new Event('focus'));await waitFor(()=>expect(mocks.budget).toHaveBeenCalledTimes(2));expect(mocks.notify).toHaveBeenCalledOnce();
  mocks.path='/learning/reading';view.rerender(<BillingBudgetNotifier/>);expect(mocks.budget).toHaveBeenCalledTimes(2);expect(mocks.notify).toHaveBeenCalledOnce();
  mocks.budget.mockResolvedValue({status:'possibly_exceeded',account_id:'other',month:'2026-11',version:2});
  window.dispatchEvent(new Event('focus'));await waitFor(()=>expect(mocks.budget).toHaveBeenCalledTimes(3));expect(mocks.notify).toHaveBeenCalledOnce();
  mocks.budget.mockResolvedValue({status:'incomplete',account_id:'one',month:'2026-11',version:2});
  window.dispatchEvent(new Event('focus'));await waitFor(()=>expect(mocks.budget).toHaveBeenCalledTimes(4));expect(mocks.notify).toHaveBeenCalledOnce();
});

it.each(["no_budget", "not_configured"])("sleeps after %s until policy changes", async status => {
  vi.useFakeTimers();
  mocks.budget.mockResolvedValue({ status, account_id: "one" });
  render(<BillingBudgetNotifier />);
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(mocks.budget).toHaveBeenCalledOnce();
  window.dispatchEvent(new Event("focus"));
  document.dispatchEvent(new Event("visibilitychange"));
  await act(() => vi.advanceTimersByTimeAsync(120_000));
  expect(mocks.budget).toHaveBeenCalledOnce();
  mocks.budget.mockResolvedValue({ status: "below_threshold_estimate", account_id: "one" });
  window.dispatchEvent(new Event("deeptutor:billing-policy-changed"));
  await act(() => vi.advanceTimersByTimeAsync(60_000));
  expect(mocks.budget).toHaveBeenCalledTimes(3);
});

it('distinguishes 0 cold-start cache from unsupported — and formats reasoning_tokens in LearningBilling', async () => {
  const base = fixture();
  mocks.bill.mockResolvedValue({
    ...base,
    rows: [
      {
        ...base.rows[0],
        call_id: 'gemini-cold',
        model: 'gemini-2.5-pro',
        tokens: {
          total_tokens: 27012,
          prompt_tokens: 25079,
          completion_tokens: 490,
          cache_read_input_tokens: 0,
          reasoning_tokens: 1443,
        },
      },
      {
        ...base.rows[0],
        call_id: 'legacy-unknown',
        model: 'custom-model',
        tokens: {
          total_tokens: 100,
          prompt_tokens: 80,
          completion_tokens: 20,
          cache_read_input_tokens: null,
          reasoning_tokens: null,
        },
      },
    ],
  });
  render(<LearningBilling />);
  expect(await screen.findByText('gemini-2.5-pro', { selector: 'td' })).toBeVisible();
  for (const summary of screen.getAllByText('Call and price details')) {
    fireEvent.click(summary);
  }
  expect(screen.getByText(/Cached tokens: 0 \(usage\.coldCacheShort\)/)).toBeVisible();
  expect(screen.getByText(/Reasoning tokens: 1,443/)).toBeVisible();
  expect(screen.getByText(/Cached tokens: — · Reasoning tokens: —/)).toBeVisible();
});

it('supports boolean true as well as numeric 1 for tokens.implicit_cache_supported in LearningBilling', async () => {
  const base = fixture();
  mocks.bill.mockResolvedValue({
    ...base,
    rows: [
      {
        ...base.rows[0],
        call_id: 'bool-implicit-true',
        model: 'gemini-bool-cache',
        tokens: {
          total_tokens: 500,
          prompt_tokens: 400,
          completion_tokens: 100,
          cache_read_input_tokens: null,
          implicit_cache_supported: true as unknown as number,
        },
      },
    ],
  });
  render(<LearningBilling />);
  expect(await screen.findByText('gemini-bool-cache', { selector: 'td' })).toBeVisible();
  fireEvent.click(screen.getByText('Call and price details'));
  expect(screen.getByText(/Cached tokens: 0 \(usage\.coldCacheShort\)/)).toBeVisible();
});
