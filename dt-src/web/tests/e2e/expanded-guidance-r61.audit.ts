import {mkdir,writeFile} from 'node:fs/promises';
import {expect,test,type Locator} from '@playwright/test';
import {mockUiRuntime} from './fixtures/ui-runtime';
async function reachable(control:Locator){await control.scrollIntoViewIfNeeded();await expect.poll(()=>control.evaluate(node=>{const r=node.getBoundingClientRect();return r.height>0&&node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})).toBe(true)}
for(const theme of ['glacier','study','light','dark','snow'])for(const language of ['zh','en'])for(const width of [390,1440])for(const motion of ['reduce','no-preference'] as const){
 test(`${theme}-${language}-${width}-${motion}: roles, guides and linked tasks`,async({page,context})=>{
  const root=process.env.R61_FIXTURE_DIR!,zh=language==='zh',label=(cn:string,en:string)=>zh?cn:en,prefix=`${root}/captures/${theme}-${language}-${width}-${motion}`;
  await mkdir(root+'/captures',{recursive:true});await page.setViewportSize({width,height:width===390?844:1000});await page.emulateMedia({reducedMotion:motion});await mockUiRuntime(context,{theme,language});
  const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));let creates=0;const cards:Record<string,unknown>[]=[];
  await context.route(url=>url.pathname==='/api/settings/llm-options',r=>r.fulfill({json:{active:{profile_id:'p',model_id:'m'},options:[{profile_id:'p',model_id:'m',model_name:'Configured model',model:'model',profile_name:'Local setup',is_active_default:true}]}}));
  await context.route(url=>url.pathname==='/api/personas',r=>r.fulfill({json:{personas:[{name:'peer',description:'Curious study partner who thinks alongside you, challenges ideas, and explores together',source:'builtin',read_only:true},{name:'teacher',description:'Patient Socratic tutor who guides through questions instead of giving direct answers',source:'builtin',read_only:true}]}}));
  await context.route(url=>url.pathname==='/api/partner-groups',r=>r.fulfill({json:[]}));
  await context.route(url=>url.pathname==='/api/partners',r=>{if(r.request().method()==='POST'){creates++;return r.fulfill({json:{partner_id:'saved',name:'Statistics companion',running:false,start_error:'Synthetic unavailable model',provisioning:{copied:{},errors:[]}}})}return r.fulfill({json:[]})});
  await context.route(url=>url.pathname.startsWith('/api/task-board'),r=>{if(r.request().method()==='POST'){const data=r.request().postDataJSON();cards.push({id:'task1',...data,status:'todo',archived:false,workspace_id:'',created_at:'2026-11-13',updated_at:'2026-11-13'})}return r.fulfill({json:{cards,session_links:[],colors:{todo:'#2563eb',doing:'#a16207',done:'#15803d'},revision:cards.length}})});
  await context.route(url=>url.pathname.startsWith('/api/calendar/'),r=>{const path=new URL(r.request().url()).pathname;return r.fulfill({json:path.endsWith('/calendars')?{calendars:[{id:'default',name:'',is_default:true,visible:true,color:'#2f6fde',position:0}],revision:0}:path.endsWith('/events')?{occurrences:[],revision:0}:path.endsWith('/layers')?{workspace_id:'',reviews:[],automations:[],footprints:[]}:{}})});
  await context.route(url=>url.pathname==='/api/system/update',r=>r.fulfill({json:{current_version:'1.7.2',check_enabled:true,checked_at:'2026-11-13',cached:false,check_error:'',update_available:false,release:{version:'1.7.2',name:'Current',published_at:'',url:'',excerpt:'',migration_warning:false},installation:{mode:'source',automatic_update:false,command:'',reason:''},launcher_managed:true,is_admin:true,job:null}}));
  const shot=async(name:string)=>{expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.screenshot({path:prefix+'-'+name+'.png',animations:'disabled'})};
  await page.goto('/partners/new');await expect(page.getByText('Configured model',{exact:false})).toBeVisible();
  const create=page.getByRole('button',{name:label('创建伙伴','Create partner'),exact:true});await reachable(create);await create.click();
  const name=page.getByRole('textbox',{name:label('伙伴名字（必填）','Partner name (required)'),exact:true});await expect(name).toBeFocused();expect(creates).toBe(0);await shot('required-name');
  await name.fill(label('概率统计搭档','Statistics companion'));const roles=page.locator('[data-partner-role-picker]');await expect(roles.getByRole('radio')).toHaveCount(8);await shot('roles');
  for(const old of ['启发导师','复述搭档','联想记忆师'])expect(await roles.getByText(old,{exact:true}).count()).toBe(0);
  const custom=page.getByRole('button',{name:label('创建／选用自定义角色','Create / choose a custom role'),exact:true});await reachable(custom);await custom.click();
  const dialog=page.getByRole('dialog');await expect(dialog).toBeVisible();await shot('custom-role');
  const use=dialog.getByRole('button',{name:label('使用这个角色','Use this role'),exact:true});await reachable(use);await use.click();await expect(dialog.getByRole('textbox').first()).toBeFocused();
  await page.keyboard.press('Escape');await expect(dialog).toHaveCount(0);await expect(custom).toBeFocused();
  const guide=page.locator('[data-context-guide]');const help=guide.getByRole('button',{name:label('本页使用指南','How to use this page'),exact:true});await reachable(help);await help.click();
  await expect(guide.locator('article')).toContainText(label('伙伴是可选的','A partner is optional'));await shot('partner-guide');
  await page.goto('/personalization');await page.locator('[data-context-guide]').getByRole('button',{name:label('本页使用指南','How to use this page'),exact:true}).click();await expect.poll(()=>page.locator('[data-feature-guide] ol li').count()).toBeGreaterThanOrEqual(3);await shot('personalization-guide');
  await page.goto('/space/mcp');await page.locator('[data-context-guide]').getByRole('button',{name:label('本页使用指南','How to use this page'),exact:true}).click();await expect(page.locator('[data-feature-guide]')).toContainText('MCP');await shot('mcp-guide');
  await page.goto('/chat');await expect(page.locator('[data-textbook-entry]')).toBeVisible();await expect(page.getByRole('radiogroup',{name:label('检索范围','Search scope')}).getByRole('radio')).toHaveCount(2);await reachable(page.locator('[data-composer-send]'));await shot('composer');
  await page.goto('/learning/books');await page.locator('[data-context-guide]').getByRole('button',{name:label('加入看板','Add to board'),exact:true}).click();
  const add=page.getByRole('dialog');await add.getByRole('textbox',{name:label('任务标题','Task title')}).fill(label('完成三道正态分布练习','Complete three normal-distribution questions'));await shot('add-task');await add.getByRole('button',{name:label('添加','Add'),exact:true}).click();await expect(add.getByRole('link',{name:label('打开看板','Open board')})).toBeVisible();await add.getByRole('link',{name:label('打开看板','Open board')}).click();
  const source=page.getByRole('link',{name:label('返回学习来源','Return to learning source')});await expect(source).toBeVisible();await expect(source).toHaveAttribute('href',/\/learning\/books/);await shot('kanban');
  const schedule=page.getByRole('link',{name:label('安排时段','Block out time')});await reachable(schedule);await schedule.click();await expect(page.getByRole('textbox',{name:label('日程标题','Event title')})).toHaveValue(label('完成三道正态分布练习','Complete three normal-distribution questions'));await shot('calendar-draft');
  expect(errors).toEqual([]);expect(cards).toHaveLength(1);await writeFile(prefix+'.json',JSON.stringify({errors,roles:8,creates,tasks:cards.length,motion,language,theme,width}));
 })
}
