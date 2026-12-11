import { apiFetch } from '@/shared/api/client';
import type { ProviderRef } from '@/lib/model-catalog-types';

export type Cost={currency:string;lower:string;upper:string};
export type Price={price_id:string;model:string;provider_id?:string;connection_revision?:string;source:string;source_url:string;currency:string;observed_at:number;valid_from:number;expires_at:number;rates:Record<'input'|'output'|'cache_read'|'cache_write',[string,string]|null>};
export type Budget={amount:string;currency:string;threshold_percent:number;timezone:string;hard_stop?:boolean};
export type BillingPolicy={version:number;prices:Price[];budget:Budget|null;builtin_prices?:Price[]};
export type BillRow={call_id:string;started_at:number;session_id:string|null;turn_id:string|null;operation_id:string|null;task_kind:string;model:string|null;selected_model?:string|null;reported_model?:string|null;provider_id:string|null;material_id:string|null;status:string;usage_basis:string;tokens:Record<string,number|null>|null;cost:Cost|null;cost_state:string;cost_reason:string|null;price_snapshot:Price|null};
export type BillSummary={cache_read_savings?:Cost[];total_calls:number;total_tokens:number;unknown_cost_calls:number;pending_calls:number;estimated_usage_calls:number;currencies:(Cost&{priced_calls:number})[]};
export type BillReport={schema_version:1;month:string;timezone:string;summary:BillSummary;groups:{key:string|null;summary:BillSummary}[];rows:BillRow[];offset:number;limit:number;has_more:boolean;filters:Record<string,string[]>};
export type BudgetStatus={status:string;version:number;budget:Budget|null;month?:string;lower?:string;upper?:string;unknown_cost_calls?:number;pending_calls?:number;account_id?:string};

export class BillingError extends Error{constructor(public status:number){super('Billing request failed.');}}
export async function billingRequest<T>(path:string,init:RequestInit={}):Promise<T>{
  const response=await apiFetch('/api/settings/billing'+path,{...init,skipAuthRedirect:true});
  if(!response.ok)throw new BillingError(response.status);
  return response.json();
}
export const fetchBill=(params:URLSearchParams,signal?:AbortSignal)=>billingRequest<BillReport>('?'+params.toString(),{signal});
export const fetchBillingPolicy=(signal?:AbortSignal)=>billingRequest<BillingPolicy>('/policy',{signal});
export const fetchBudgetStatus=(signal?:AbortSignal)=>billingRequest<BudgetStatus>('/budget-status',{signal});
export const saveBudget=(version:number,id:string,record:Budget|null,signal?:AbortSignal)=>billingRequest<BillingPolicy>('/budget',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_version:version,request_id:id,record}),signal});
export type PriceInput={ref:ProviderRef;connection_revision:string;model:string;currency:string;source_url:string;observed_at:number;expires_at:number;rates:Price['rates']};
export const savePrice=(version:number,id:string,record:PriceInput,signal?:AbortSignal)=>billingRequest<BillingPolicy>('/prices',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_version:version,request_id:id,record}),signal});
export const budgetMessage:Record<string,string>={
  not_configured:'Budget reminders are off.',estimated_exceeded:'Estimated spending has reached the monthly budget.',possibly_exceeded:'The estimated upper bound may exceed the monthly budget.',
  estimated_near_limit:'Estimated spending has reached the reminder threshold.',possibly_near_limit:'The estimated upper bound has reached the reminder threshold.',
  incomplete:'Some calls are unpriced or pending. Remaining budget cannot be confirmed.',below_threshold_estimate:'The recorded estimate is below the reminder threshold.',
};
export const costText=(cost:Cost|null)=>cost?`${cost.currency} ${cost.lower}${cost.lower!==cost.upper?' – '+cost.upper:''}`:'—';
