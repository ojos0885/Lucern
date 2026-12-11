import {mkdir} from 'node:fs/promises';
import {expect,test} from '@playwright/test';
import {mockUiRuntime} from './fixtures/ui-runtime';

for(const theme of ['glacier','study','light','dark','snow'])for(const language of ['zh','en'])for(const width of [390,1440]){
 test(`${theme}-${language}-${width}: automatic study-time reference`,async({page,context})=>{
  const root=process.env.R62_FIXTURE_DIR!,zh=language==='zh',label=(a:string,b:string)=>zh?a:b;
  await mkdir(root+'/captures',{recursive:true});await page.setViewportSize({width,height:width===390?844:1000});await mockUiRuntime(context,{theme,language});
  const now=Date.now()/1000,plan={profile_id:'p',model_id:'m',capability:'immersive_reading',material_id:'',currency:'CNY',funding_source:'official_balance',tasks_per_hour_min:'5',tasks_per_hour_max:'10'};
  let missing=false,writes=0;
  await context.route(url=>url.pathname.startsWith('/api/settings/study-duration'),r=>{
   if(r.request().method()!=='GET'){writes++;return r.fulfill({status:405,json:{}})}
   return r.fulfill({json:{schema_version:1,generated_at:now,valid_until:now+600,context_revision:'a'.repeat(64),policy:{version:0,plan:null},effective_plan:plan,default_target:{profile_id:'p',model_id:'m'},targets:[{profile_id:'p',model_id:'m',model:'test',name:'DeepSeek-V4.1-Flash',profile_name:'SiliconFlow'}],capabilities:['immersive_reading','chat','deep_solve'],status:missing?'insufficient_data':'ready',estimate:missing?null:{hours_lower:'8.50',hours_upper:'21.00',hourly_cost_lower:'0.50',hourly_cost_upper:'1.00',currency:'CNY'},reasons:missing?['balance_missing','price_missing','samples_insufficient']:[],balance:missing?null:{amount:'10',currency:'CNY',source:'official_balance',observed_at:now-10,expires_at:now+600},remaining_funds:null,current_price:null,sample:{completed_tasks:missing?0:6,minimum_required:3,confidence:'preliminary',cost_lower:'0.1',cost_upper:'0.2',failed_or_cancelled_tasks:0,failed_or_interrupted_calls:0},minimum_samples:3,lookback_days:30}})
  });
  await page.goto('/settings/usage');
  const section=page.getByRole('region',{name:label('预计可用学习时长','Estimated available study time'),exact:true});
  await expect(section.getByText(/8.50 – 21.00/)).toBeVisible();
  await section.scrollIntoViewIfNeeded();expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await expect(section.getByRole('textbox')).toHaveCount(0);
  await page.screenshot({path:`${root}/captures/${theme}-${language}-${width}-duration.png`,animations:'disabled'});
  await section.getByRole('button',{name:label('调整估算范围','Adjust estimate scope')}).click();
  await expect(section.getByRole('combobox')).toHaveCount(4);await expect(section.getByRole('textbox')).toHaveCount(0);
  await section.getByRole('button',{name:label('取消','Cancel'),exact:true}).click();
  missing=true;await section.getByRole('button',{name:label('重新计算时长','Recalculate study time')}).click();
  await expect(section.getByText(/8.50 – 21.00/)).toHaveCount(0);await expect(section.getByRole('listitem')).toHaveCount(3);expect(writes).toBe(0);
 });
}
