import {apiFetch} from '@/shared/api/client';
import type {Price} from '@/lib/billing';
export type DurationPlan={profile_id:string;model_id:string;capability:string;material_id:string;currency:string;funding_source:string;tasks_per_hour_min:string;tasks_per_hour_max:string;route_revision?:string;confirmed_at?:number};
export type DurationReport={schema_version:1;account_id?:string;generated_at:number;valid_until:number;context_revision:string;status:string;reasons:string[];
  effective_plan?:DurationPlan;pace_assumption?:{source:'preset';tasks_per_hour_min:string;tasks_per_hour_max:string};
  policy:{version:number;plan:DurationPlan|null};default_target:{profile_id:string;model_id:string}|null;
  targets:{profile_id:string;model_id:string;model:string;name:string;profile_name:string}[];capabilities:string[];
  estimate:{hours_lower:string;hours_upper:string;hourly_cost_lower:string;hourly_cost_upper:string;currency:string}|null;
  balance:{amount:string;currency:string;source:string;observed_at:number;expires_at:number}|null;
  remaining_funds:{lower:string;upper:string;spending_lower:string;spending_upper:string;priced_calls_since_observation:number}|null;
  current_price:Price|null;sample:{completed_tasks:number;minimum_required:number;cost_lower:string|null;cost_upper:string|null;failed_or_cancelled_tasks:number;failed_or_interrupted_calls:number;confidence?:string}|null;
  lookback_days:number;minimum_samples:number;legacy_calls_excluded?:number};
export class DurationError extends Error{constructor(public status:number){super('Study duration request failed.');}}
async function request<T>(path:string,init:RequestInit={}):Promise<T>{
  const response=await apiFetch('/api/settings/study-duration'+path,{...init,skipAuthRedirect:true});
  if(!response.ok)throw new DurationError(response.status);
  return response.json();
}
export const getStudyDuration=(signal?:AbortSignal)=>request<DurationReport>('',{signal});
export const saveDurationPlan=(version:number,context:string,id:string,plan:DurationPlan|null,signal?:AbortSignal)=>request<DurationReport['policy']>('/plan',{method:'PUT',headers:{'Content-Type':'application/json'},signal,body:JSON.stringify({expected_version:version,expected_context_revision:context,request_id:id,plan:plan?Object.fromEntries(Object.entries(plan).filter(([k])=>!['route_revision','confirmed_at'].includes(k))):null})});
export const durationTaskLabels:Record<string,string>={immersive_reading:'Textbook explanation',chat:'Question and answer',deep_solve:'Detailed problem solving'};
export const durationReasons:Record<string,string>={
  pace_missing:'Enter your learning pace before estimating hours.',pace_expired:'Confirm your learning pace again; its observation is over 30 days old.',
  route_changed:'Model routing changed. Confirm the new setup and collect matching tasks.',model_unavailable:'The selected saved model is unavailable.',
  provider_identity_unknown:'The provider or credential identity could not be confirmed.',provider_unavailable:'The provider reports unavailable funds or rejected authentication.',
  balance_missing:'No usable balance observation. Query supported official funds or record a manual balance snapshot.',
  balance_expired:'The balance observation is expired or over 24 hours old. Update it first.',
  balance_currency_or_kind_mismatch:'No account balance in this currency. A key limit or personal budget is not a balance.',
  balance_time_unconfirmed:'The balance observation time could not be confirmed.',balance_overlaps_call:'A call overlaps the balance observation. Update the balance after it finishes.',
  spending_since_balance_unknown:'Some spending after the balance observation is unknown or pending.',spending_currency_mismatch:'Spending after the balance uses another currency; no conversion was assumed.',
  price_missing:'A current model price is missing.',price_expired:'The current price snapshot has expired.',transport_unknown:'The model pricing channel could not be confirmed.',
  price_currency_mismatch:'The price and balance use different currencies.',
  task_completion_unconfirmed:'Some task outcomes could not be confirmed.',tasks_in_progress:'Matching tasks are still running. Recalculate after they finish.',
  task_boundary_unconfirmed:'A task crosses the evidence window or has just finished. Recalculate with a complete task record.',
  evidence_changed:'The underlying evidence changed during calculation. Recalculate before using an interval.',
  sample_route_mixed:'A task used more than one routing revision; its complete cost is not comparable.',
  multiple_funding_sources:'A task used multiple funding sources. Combined duration estimates are not available yet.',
  sample_cost_unknown:'A matching task contains unknown costs or unfinished calls.',sample_currency_mismatch:'Matching task costs use different currencies.',
  sample_price_changed:'Task samples use an older price version. Collect tasks at the current price.',
  samples_insufficient:'At least three completed comparable tasks are needed.',sample_range_too_large:'There are too many matching tasks for this bounded estimate.',
  estimate_expired:'This estimate needs refreshed evidence.',zero_cost_sample:'Zero-cost samples do not prove unlimited learning time.',duration_range_too_large:'The observed cost is too small for a useful bounded duration estimate.',
};
