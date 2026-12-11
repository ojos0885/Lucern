import { mkdir, writeFile } from 'node:fs/promises';
import { expect, test, type Locator } from '@playwright/test';
import { mockUiRuntime } from './fixtures/ui-runtime';

async function reachable(control: Locator) {
  await control.scrollIntoViewIfNeeded();
  await expect.poll(() => control.evaluate(node => { const r=node.getBoundingClientRect(); return r.height>0 && node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)); })).toBe(true);
}
for(const theme of ['glacier','study','light','dark','snow']) for(const language of ['zh','en']) for(const width of [390,1280,1440]) for(const motion of ['reduce','no-preference'] as const) {
  test(`${theme}-${language}-${width}-${motion}: reasoning, import, learning and video`, async ({page,context}) => {
    const zh=language==='zh',label=(a:string,b:string)=>zh?a:b;
    const root=process.env.R63_FIXTURE_DIR!,prefix=`${root}/captures/${theme}-${language}-${width}-${motion}`;
    await mkdir(root+'/captures',{recursive:true});await page.setViewportSize({width,height:width===390?844:1000});await page.emulateMedia({reducedMotion:motion});await mockUiRuntime(context,{theme,language});
    const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
    await context.route(url=>url.pathname==='/api/dashboard/learning-index',r=>r.fulfill({json:{sources:{books:[],mastery:[],reading:[],watching:[],practice:[]},failed:[]}}));
    const option={profile_id:'p',model_id:'m',provider:'siliconflow',model:'deepseek-ai/DeepSeek-V4.1-Flash',model_name:'Flash',profile_name:'Fixture',is_active_default:true,supported_reasoning_efforts:['high','max']};
    await context.route(url=>url.pathname==='/api/settings/llm-options',r=>r.fulfill({json:{active:{profile_id:'p',model_id:'m'},options:[option]}}));
    const shot=async(name:string)=>{expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.mouse.move(width-5,5);await page.screenshot({path:prefix+'-'+name+'.png',animations:'disabled'});};
    await page.goto('/chat');const trigger=page.getByRole('button',{name:label('推理强度: Auto','Reasoning effort: Auto'),exact:true});await reachable(trigger);await trigger.click();
    const menu=page.getByRole('dialog',{name:label('推理强度','Reasoning effort'),exact:true});await expect(menu).toBeVisible();await expect(menu.getByRole('option')).toHaveText(['Auto','High','Max']);
    const box=(await menu.boundingBox())!;expect(box.x).toBeGreaterThanOrEqual(0);expect(box.x+box.width).toBeLessThanOrEqual(width);expect(box.y).toBeGreaterThanOrEqual(0);await shot('reasoning');
    await menu.getByRole('option',{name:'Max',exact:true}).click();await expect(page.locator('[data-reasoning-selector]')).toHaveAttribute('data-effort','max');
    const chosen=page.getByRole('button',{name:label('推理强度: Max','Reasoning effort: Max')});await expect(chosen).toBeFocused();await chosen.press('Enter');await expect(menu.getByRole('option',{name:'Max',exact:true})).toBeFocused();await page.keyboard.press('Home');await expect(menu.getByRole('option',{name:'Auto',exact:true})).toBeFocused();await page.keyboard.press('Escape');await expect(chosen).toBeFocused();
    const preferences=page.getByRole('button',{name:new RegExp(label('偏好','Preferences'))});await preferences.click();await expect(page.getByRole('dialog',{name:label('偏好','Preferences'),exact:true})).toBeVisible();await chosen.click();await expect(menu).toBeVisible();await expect(page.getByRole('dialog',{name:label('偏好','Preferences'),exact:true})).toHaveCount(0);await page.keyboard.press('Escape');
    const addBook=page.getByRole('link',{name:label('去新增教材','Add a textbook'),exact:true});await reachable(addBook);await addBook.click();await expect(page).toHaveURL(/knowledge-bases\?create=textbook/);await expect(page.getByRole('dialog')).toBeVisible();await shot('textbook-import');await page.keyboard.press('Escape');await expect(page).not.toHaveURL(/create=textbook/);
    await page.goto('/learning');const launchpad=page.locator('[data-learning-launchpad]');await expect(launchpad.getByRole('heading',{name:label('备考练习','Exam preparation')})).toBeVisible();await expect(launchpad.getByRole('link')).toHaveCount(4);await page.evaluate(()=>document.fonts.ready);await shot('learning');
    await launchpad.getByRole('link',{name:new RegExp(label('视频学习','Video learning'))}).click();const video=page.getByRole('dialog',{name:label('添加视频','Add video'),exact:true});await expect(video).toBeVisible();
    const input=video.getByRole('textbox',{name:label('YouTube 视频链接','YouTube video link')});await expect(input).toBeFocused();await input.fill('https://b23.tv/example');await input.press('Enter');await expect(video.getByRole('alert')).toContainText(label('单个 YouTube','single YouTube'));await expect(video.getByRole('button',{name:label('导入并开始学习','Import and start learning')})).toBeDisabled();
    await input.fill('https://youtu.be/JGeTcRfKgBo');await input.press('Enter');await expect(video.getByRole('alert')).toHaveCount(0);await expect(video.getByText('www.youtube.com/watch?v=JGeTcRfKgBo',{exact:true})).toBeVisible();await expect(video.getByRole('button',{name:label('导入并开始学习','Import and start learning')})).toBeEnabled();await shot('video-import');
    await page.keyboard.press('Escape');await expect(video).toHaveCount(0);await expect(page).not.toHaveURL(/video=1/);await page.getByText(label('视频学习能做什么，怎样开始？','How video learning works'),{exact:true}).click();await expect(page.locator('[data-video-learning] ol li')).toHaveCount(3);await shot('video-guide');
    expect(errors).toEqual([]);await writeFile(prefix+'.json',JSON.stringify({errors,reasoningBounds:box,checks:['levels','scope','keyboard','mutual-exclusion','textbook-import','launchpad','video-input','video-guide']}));
  });
}
