import {mkdir,writeFile} from 'node:fs/promises';
import {expect,test,type Locator} from '@playwright/test';
import {mockUiRuntime} from './fixtures/ui-runtime';

async function reachable(control:Locator){await control.scrollIntoViewIfNeeded();await expect.poll(()=>control.evaluate(node=>{const r=node.getBoundingClientRect();return r.height>0&&node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})).toBe(true)}
const cn=String.raw`条件概率的关键是：**把“已经发生的条件”作为新的观察范围**。这里先要求 $P(A)>0$。

## 从公式理解

$$
P(B\mid A)=\frac{P(AB)}{P(A)}
$$

1. 分母 $P(A)$：只考虑条件事件 $A$ 已发生的范围。
2. 分子 $P(AB)$：在这个范围内，事件 $B$ 也发生的部分。

## 教材依据

[原文] 设 A、B 是两个事件，且 P(A)>0。条件概率是在事件 A 发生的条件下事件 B 发生的概率。[PDF 物理页 25](#page-25)

## 为什么要除以 P(A)

[推导] 观察范围变为 A 后，需要把这一范围内的概率重新归一化，才能按新的条件比较事件发生的可能性。

不要把 P(B|A) 和 P(A|B) 混为一谈：条件事件不同，分母也不同。`;
const en=String.raw`Conditional probability **narrows the observation space to the event already known to occur**. The defining formula requires $P(A)>0$.

## Read the formula

$$
P(B\mid A)=\frac{P(AB)}{P(A)}
$$

1. The denominator $P(A)$ sets the probability of the conditioning event.
2. The numerator $P(AB)$ counts the intersection: both events occur.

## Textbook evidence

[source] Conditional probability describes the probability of B given that A occurs. [PDF physical page 25](#page-25)

## Why divide by P(A)

[derivation] Rescale the probabilities within A so that the entire conditioning event has probability one.

Keep P(B|A) separate from P(A|B): they condition on different events.`;

for(const theme of ['glacier','study','light','dark','snow'])for(const language of ['zh','en'])for(const width of [390,1280,1440])for(const motion of ['reduce','no-preference'] as const){
 test(`${theme}-${language}-${width}-${motion}: reading, controls and task actions`,async({page,context})=>{
  const root=process.env.R62_FIXTURE_DIR!,zh=language==='zh',label=(a:string,b:string)=>zh?a:b,prefix=`${root}/captures/${theme}-${language}-${width}-${motion}`;
  await mkdir(root+'/captures',{recursive:true});await page.setViewportSize({width,height:width===390?844:1000});await page.emulateMedia({reducedMotion:motion});await mockUiRuntime(context,{theme,language});
  const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
  const option={profile_id:'p',model_id:'m',provider:'siliconflow',model:'deepseek-ai/DeepSeek-V4.1-Flash',model_name:'Flash',profile_name:'Fixture',is_active_default:true};
  await context.route(url=>url.pathname==='/api/settings/llm-options',r=>r.fulfill({json:{active:{profile_id:'p',model_id:'m'},options:[option]}}));
  await context.route(url=>url.pathname==='/api/personas',r=>r.fulfill({json:{personas:[{name:'peer',description:'Curious study partner who thinks alongside you, challenges ideas, and explores together',source:'builtin',read_only:true}]}}));
  await context.route(url=>url.pathname==='/api/partners'||url.pathname==='/api/partner-groups',r=>r.fulfill({json:[]}));
  let running=false;const now=()=>Date.now()/1000;
  const message=(role:string,id:number,content:string)=>({id,session_id:'readability',role,content,capability:'chat',events:running&&role==='assistant'?[{type:'thinking',source:'chat',stage:'responding',content:'',timestamp:now(),metadata:{}}]:[],attachments:[],metadata:{},created_at:now(),parent_message_id:id===1?null:1});
  await context.route(url=>url.pathname==='/api/sessions/readability',r=>r.fulfill({json:{id:'readability',session_id:'readability',title:label('条件概率怎么理解','Understanding conditional probability'),created_at:now(),updated_at:now(),status:running?'running':'idle',preferences:{capability:'chat',language,llm_selection:{profile_id:'p',model_id:'m',reasoning_effort:'high'}},active_turns:running?[{turn_id:'r62-turn',status:'running'}]:[],messages:[message('user',1,label('条件概率怎么理解？','How does conditional probability work?')),message('assistant',2,zh?cn:en)],leaf_message_id:2,selected_leaf_message_id:2}}));
  let cancels=0;
  await context.routeWebSocket('**/ws*',socket=>{socket.onMessage(raw=>{const data=JSON.parse(String(raw));if(data.type==='ping')socket.send(JSON.stringify({type:'pong',protocol_version:'2.0'}));if(data.type==='cancel_turn'){cancels++;socket.send(JSON.stringify({type:'command_ack',command_id:data.command_id,command_type:'cancel_turn',turn_id:'r62-turn',accepted:true,protocol_version:'2.0'}));socket.send(JSON.stringify({type:'done',source:'chat',stage:'responding',content:'',timestamp:now(),session_id:'readability',turn_id:'r62-turn',seq:1,protocol_version:'2.0',metadata:{status:'cancelled'}}))}})});
  const cards:Record<string,unknown>[]=[];
  await context.route(url=>url.pathname.startsWith('/api/task-board'),r=>{if(r.request().method()==='POST')cards.push({id:'task1',...r.request().postDataJSON(),status:'todo',archived:false,workspace_id:'',created_at:'2026-11-13',updated_at:'2026-11-13'});return r.fulfill({json:{cards,session_links:[],colors:{todo:'#2563eb',doing:'#a16207',done:'#15803d'},revision:cards.length}})});
  const shot=async(name:string)=>{expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.screenshot({path:prefix+'-'+name+'.png',animations:'disabled'})};
  await page.goto('/chat/readability');await expect(page.locator('.katex-display')).toBeVisible();
  const prose=page.locator('.dt-learning-prose').first();const scroller=page.locator('[data-chat-scroll-root]');await scroller.evaluate(el=>el.scrollTop=0);await page.evaluate(()=>document.fonts.ready);await shot('answer');
  const typography=await prose.evaluate(el=>{const s=getComputedStyle(el),p=el.querySelector('p')!;return {font:s.fontFamily,size:s.fontSize,lineHeight:s.lineHeight,width:el.getBoundingClientRect().width,paragraphGap:getComputedStyle(p).marginBottom}});
  expect(typography.font).not.toMatch(/Lora|Times New Roman/);expect(parseFloat(typography.paragraphGap)).toBeGreaterThan(15);
  const reasoning=page.getByRole('combobox',{name:label('推理强度','Reasoning effort')});await reachable(reasoning);await expect(reasoning).toHaveValue('high');await reasoning.selectOption('max');await expect(reasoning).toHaveValue('max');await shot('reasoning');
  
  const preferences=page.getByRole('button',{name:new RegExp(label('偏好','Preferences'))});await reachable(preferences);await preferences.click();await expect(page.getByRole('dialog',{name:label('偏好','Preferences'),exact:true})).toBeVisible();await expect(page.getByRole('dialog',{name:label('资源','Resources'),exact:true})).toHaveCount(0);await shot('preferences');await page.keyboard.press('Escape');await expect(preferences).toBeFocused();
  const resources=page.getByRole('button',{name:label('资源','Resources'),exact:true});await resources.click();await expect(page.getByRole('dialog',{name:label('资源','Resources'),exact:true})).toBeVisible();await expect(page.getByRole('dialog',{name:label('偏好','Preferences'),exact:true})).toHaveCount(0);await page.keyboard.press('Escape');
  running=true;await page.reload();const wait=page.locator('[data-task-wait]');await expect(wait).toBeVisible();await expect(wait.locator('[data-last-progress]')).toHaveCount(0);await shot('waiting');const details=wait.getByRole('button',{name:label('查看任务详情','View task details')});await details.click();await expect(wait.locator('[data-last-progress]')).toBeVisible();await shot('wait-details');
  await page.locator('[data-composer-send]').click();await expect(wait).toHaveCount(0);expect(cancels).toBe(1);running=false;
  await page.goto('/learning/books');const guide=page.locator('[data-context-guide]');const help=guide.getByRole('button',{name:label('本页使用指南','How to use this page'),exact:true});await expect(help).toBeVisible();expect(await help.innerText()).toBe('');await reachable(help);await help.click();await expect(guide.getByRole('link',{name:label('查看所有模块指南','Open all guides')})).toBeVisible();await expect(guide.locator('[data-feature-guide]')).toBeVisible();await shot('help');await guide.getByRole('button',{name:label('收起本页指南','Close this guide')}).click();await page.locator('[data-context-guide]').getByRole('button',{name:label('加入看板','Add to board'),exact:true}).click();const dialog=page.getByRole('dialog');await dialog.getByRole('textbox',{name:label('任务标题','Task title')}).fill(label('完成条件概率练习','Complete conditional-probability practice'));const add=dialog.getByRole('button',{name:label('添加','Add'),exact:true}),cancel=dialog.getByRole('button',{name:label('取消','Cancel'),exact:true});await reachable(add);await reachable(cancel);expect(Math.abs((await add.boundingBox())!.y-(await cancel.boundingBox())!.y)).toBeLessThan(2);await shot('task-actions');await add.click();await expect(dialog.getByRole('link',{name:label('打开看板','Open board')})).toBeVisible();expect(cards).toHaveLength(1);expect(errors).toEqual([]);
  await writeFile(prefix+'.json',JSON.stringify({typography,errors,cancels,taskCreates:cards.length}));
 })
}
