import { mkdir, writeFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';
import { mockUiRuntime } from './fixtures/ui-runtime';

for (const theme of ['glacier','study','light','dark','snow']) for (const language of ['zh','en']) for (const width of [390,1440]) for (const motion of ['reduce','no-preference'] as const) {
  test(`${theme}-${language}-${width}-${motion}: compact home and model routing`, async ({page,context}) => {
    const root = process.env.R64_FIXTURE_DIR!, label = (zh:string,en:string) => language==='zh'?zh:en;
    await mkdir(root+'/captures',{recursive:true}); await page.setViewportSize({width,height:width===390?844:1000}); await page.emulateMedia({reducedMotion:motion});
    await mockUiRuntime(context,{theme,language});
    const errors:string[]=[]; page.on('pageerror',e=>errors.push(e.message));
    const catalog={version:1,connections:[{id:'fixture',name:'Route fixture',provider:'custom',source_service:'llm',base_url:'https://example.invalid/v1',api_key:'',api_version:'',service_overrides:{llm:{enabled:true,binding:'custom'}},models:[]}],services:Object.fromEntries(['llm','task','embedding','search','tts','stt','imagegen','videogen'].map(s=>[s,{active_profile_id:null,active_model_id:null,profiles:[]}]))};
    let detects=0;
    let gateway = {mode:'inherit', revision:'0', onboarding:'pending', needs_setup:true, local_proxy_url:''};
    await context.route(url=>url.pathname==='/api/settings/network/gateway',async r=>{
      if(r.request().method()==='PUT') gateway={...gateway,...r.request().postDataJSON(),needs_setup:false,revision:String(Number(gateway.revision)+1)};
      await r.fulfill({json:gateway});
    });
    await context.route(url=>url.pathname==='/api/settings',r=>r.fulfill({json:{ui:{theme,language,response_language:language},catalog,providers:{llm:[{value:'custom',label:'Custom',base_url:'',requires_api_key:true,api_formats:['auto','openai_chat','anthropic']}]},connection_targets:[]}}));
    await context.route(url=>url.pathname==='/api/dashboard/learning-index',r=>r.fulfill({json:{sources:{books:[],mastery:[],reading:[],watching:[],practice:[]},failed:[]}}));
    await context.route(url=>url.pathname==='/api/settings/network/local-proxies',r=>{detects++;return r.fulfill({json:{status:'checked',candidates:[{proxy_url:'http://127.0.0.1:7897',application:'fixture'}],checked_at:'2026-11-13T15:00:00Z'}});});
    const shot=async(name:string)=>{expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.mouse.move(width-5,5);await page.screenshot({path:`${root}/captures/${theme}-${language}-${width}-${motion}-${name}.png`,animations:'disabled'});};
    await page.goto('/chat');
    await expect(page.locator('[data-network-welcome]')).toBeVisible();
    const homeGuide=page.locator('[data-context-guide]');
    const help=homeGuide.getByRole('link',{name:label('使用方法','How to use'),exact:true});await expect(help).toBeVisible();
    await expect(homeGuide.locator('button[aria-controls]')).toHaveCount(0);
    await expect(page.locator('[data-partner-invitation]').getByRole('link',{name:label('使用方法','How to use'),exact:true})).toHaveCount(0);
    const plus=page.getByRole('button',{name:label('更多输入操作','More input actions'),exact:true});await plus.click();
    const menu=page.getByRole('menu',{name:label('更多输入操作','More input actions'),exact:true});await expect(menu.getByRole('menuitem')).toHaveCount(1);await expect(menu.getByRole('menuitem')).toHaveText(label('添加附件','Add attachment'));await shot('attachment-menu');
    const chooser=page.waitForEvent('filechooser');await menu.getByRole('menuitem').click();await chooser;await expect(menu).toHaveCount(0);
    await help.click();await expect(page).toHaveURL(/\/help\?/);await expect(page.getByRole('heading').first()).toBeVisible();
    await page.goto('/learning');await expect(page.locator('[data-context-guide] button[aria-controls]')).toBeVisible();await expect(page.locator('[data-context-guide]').getByRole('link',{name:label('使用方法','How to use'),exact:true})).toHaveCount(0);
    await page.goto('/settings/llm?provider=connection%3Afixture');
    await page.getByTestId('provider-advanced-connection').locator('summary').click();
    const editor=page.locator('[data-model-network]');await expect(editor).toBeVisible();expect(detects).toBe(0);
    await editor.locator('label').filter({has:page.getByRole('radio',{name:label('本机代理','Local proxy'),exact:true})}).click();await expect(editor.getByRole('radio',{name:label('本机代理','Local proxy'),exact:true})).toBeChecked();expect(detects).toBe(0);
    await editor.getByRole('button',{name:label('检测本机代理','Detect local proxy'),exact:true}).click();
    await editor.getByRole('button',{name:label('使用此地址','Use this address'),exact:true}).click();expect(detects).toBe(1);
    await expect(editor.getByRole('textbox')).toHaveValue('http://127.0.0.1:7897');await editor.getByText(label('如何连接','How to connect'),{exact:true}).click();await expect(editor.locator('ol li')).toHaveCount(3);await editor.scrollIntoViewIfNeeded();await shot('model-network');
    await editor.getByRole('radio',{name:label('直接连接','Direct connection'),exact:true}).focus();await page.keyboard.press('Space');await expect(editor.getByRole('radio',{name:label('直接连接','Direct connection'),exact:true})).toBeChecked();await expect(editor.getByRole('textbox')).toHaveCount(0);
    await page.goto('/settings#network');
    const managed=page.locator('[data-network-gateway]');await expect(managed).toBeVisible();
    await page.evaluate(()=>{window.scrollTo(0,0);document.querySelectorAll<HTMLElement>('*').forEach(element=>{if(element.scrollTop)element.scrollTop=0;});});
    await shot('network-start');
    await managed.getByRole('radio',{name:label('直接连接','Direct connection'),exact:true}).check();
    await managed.getByRole('button',{name:label('应用连接方式','Use selected connection'),exact:true}).click();
    await expect.poll(()=>gateway.mode).toBe('direct');
    await shot('integrated-network');
    expect(errors).toEqual([]);await writeFile(`${root}/captures/${theme}-${language}-${width}-${motion}.json`,JSON.stringify({errors,detects,checks:['attachment-only','file-chooser','home-help-location','other-page-help','on-demand-detection','draft-selection','direct-clears-proxy','guide','overflow','first-network-guide','select-application-route']}));
  });
}
