import { expect, test, type Locator } from '@playwright/test';
import { mockUiRuntime } from './fixtures/ui-runtime';

const cases = [
  ['glacier','zh',1440,900], ['glacier','en',390,700],
  ['study','zh',1280,800], ['study','en',720,500],
  ['light','zh',820,700], ['light','en',1440,900],
  ['dark','zh',390,700], ['dark','en',1280,800],
  ['snow','zh',720,500], ['snow','en',820,700],
] as const;
async function reachable(control: Locator) {
  await control.scrollIntoViewIfNeeded();
  await expect.poll(()=>control.evaluate(node=>{
    const r=node.getBoundingClientRect();return node.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2));
  })).toBe(true);
}
for (const [theme,language,width,height] of cases) {
  test(`${theme}-${language}-${width}: textbook first, resume and long answer`,async({page,context},info)=>{
    await page.setViewportSize({width,height});
    await page.emulateMedia({reducedMotion:language==='zh'?'reduce':'no-preference'});
    await mockUiRuntime(context,{theme,language});
    const errors:string[]=[]; page.on('pageerror',e=>errors.push(e.message));
    const sessionId='r55-fixed-answer';
    const title=language==='zh'?'概率论与数理统计 · 条件概率与连续型随机变量（合成界面验收）':'Probability and statistics · conditional probability and continuous random variables (synthetic UI fixture)';
    const resume={resume:{material:{material_id:'r55-probability',title,page:58,total_pages:424},workspace_id:'r55-reading',saved_at:1730000000},session:{session_id:sessionId,title}};
    await context.route(url=>url.pathname==='/api/dashboard/continue-learning',r=>r.fulfill({json:resume}));
    const answer='## 条件概率 · Conditional probability\n\n已知 $P(B)>0$，则 $P(A\\mid B)=\\frac{P(AB)}{P(B)}$。先核对已知条件，再代入计算。\n\n### 分步核对\n\n1. 明确事件和样本空间。\n2. 判断条件概率的分母是否非零。\n   - 嵌套说明：检查条件事件。\n\n$$\n\\begin{aligned}P(A)&=P(AB)+P(A\\bar{B})\\\\&=P(A\\mid B)P(B)+P(A\\mid \\bar{B})P(\\bar{B})\\end{aligned}\n$$\n\n| 条件 | 公式 | 适用范围 | 说明 |\n| --- | --- | --- | --- |\n| $P(B)>0$ | $P(A\\mid B)=P(AB)/P(B)$ | 条件概率 | 分母不为零 |\n\n'+('这是固定的长中文排版样本，用来核对阅读行宽、公式编号、列表和引用，内容不会发送给模型。\n\n').repeat(10)+'结尾可达。';
    const message=(role:string,id:number,content:string)=>({id,session_id:sessionId,role,content,capability:'chat',events:[],attachments:[],metadata:{},created_at:id,parent_message_id:id===1?null:1});
    const session={id:sessionId,session_id:sessionId,title,created_at:1,updated_at:2,status:'idle',preferences:{capability:'chat',language},active_turns:[],messages:[message('user',1,'解释条件概率'),message('assistant',2,answer)],leaf_message_id:2,selected_leaf_message_id:2};
    await context.route(url=>url.pathname===`/api/sessions/${sessionId}`,r=>r.fulfill({json:session}));
    await page.goto('/chat');
    const start=page.locator('.dt-learning-start');
    await expect(start.locator('h1')).toBeInViewport();
    const choose=start.getByRole('link',{name:language==='zh'?'选择教材':'Choose a textbook'});
    await reachable(choose);await expect(choose).toHaveAttribute('href','/learning/reading/materials');
    const book=start.getByRole('link',{name:language==='zh'?'继续学习':'Continue learning',exact:true});
    await reachable(book);await expect(book).toHaveAttribute('href','/learning/reading/r55-reading?unit=58');
    await expect(start).toContainText(title);
    await page.evaluate(()=>{const root=document.querySelector('[data-chat-home]');if(root)root.scrollTop=0;});
    await page.evaluate(()=>document.fonts.ready);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    const attach=page.getByRole('button',{name:language==='zh'?'选择教材':'Choose textbook',exact:true}).first();expect((await attach.boundingBox())!.height).toBeGreaterThanOrEqual(44);
    await page.screenshot({path:info.outputPath('home.png'),animations:'disabled'});
    await start.getByRole('link',{name:language==='zh'?'继续对话':'Continue conversation'}).click();
    await expect(page).toHaveURL(new RegExp('/chat/'+sessionId));
    await expect(page.locator('.katex').first()).toBeVisible();
    const scroller=page.locator('[data-chat-scroll-root]');
    await scroller.evaluate(el=>el.scrollTop=0);
    await expect(page.getByText('条件概率 · Conditional probability',{exact:true})).toBeInViewport();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
    if(theme==='glacier') expect(await page.locator('.dt-assistant-response').first().evaluate(el=>getComputedStyle(el).backgroundColor)).toBe('rgb(249, 251, 252)');
    const typography=await page.locator('.dt-learning-prose').first().evaluate(el=>({font:getComputedStyle(el).fontSize,lineHeight:getComputedStyle(el).lineHeight,width:el.getBoundingClientRect().width}));
    expect(parseFloat(typography.font)).toBeGreaterThanOrEqual(17);
    await info.attach('typography',{body:JSON.stringify(typography),contentType:'application/json'});
    await page.screenshot({path:info.outputPath('answer.png'),animations:'disabled'});
    const editor=page.locator('.dt-composer-surface textarea').first();await reachable(editor);await editor.fill('继续核对条件');
    await expect(editor).toHaveValue('继续核对条件');
    expect(errors).toEqual([]);
  });
}
test('Resume loading, failure, retry and empty state remain distinct',async({page,context},info)=>{
  await mockUiRuntime(context,{theme:'glacier',language:'zh'});
  let fail=true;
  await context.route(url=>url.pathname==='/api/dashboard/continue-learning',async r=>{
    await new Promise(resolve=>setTimeout(resolve,500));
    return fail?r.fulfill({status:503,json:{}}):r.fulfill({json:{resume:null,session:null}});
  });
  await page.goto('/chat');
  const start=page.locator('.dt-learning-start');await expect(start.getByRole('status')).toContainText('正在读取');
  await expect(start.getByRole('status')).toContainText('暂时无法读取');
  await page.screenshot({path:info.outputPath('error.png')});
  await reachable(start.getByRole('link',{name:'选择教材'}));
  fail=false;await start.getByRole('button',{name:'重试'}).click();
  await expect(start.getByRole('status')).toContainText('正在读取');
  await expect(start).toContainText('还没有学习记录');
  await page.screenshot({path:info.outputPath('empty.png')});
});
