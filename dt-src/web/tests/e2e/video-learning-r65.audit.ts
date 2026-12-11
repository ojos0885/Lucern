import { expect, test, type BrowserContext } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import { mockUiRuntime } from './fixtures/ui-runtime';

const MID = 'cccccccccccccccc', WID = 'video-r65-fixture';
async function videoFixture(context: BrowserContext, theme: string, language: string) {
  await mockUiRuntime(context, {theme, language});
  let revision = 1, stage: string | null = null, id = 0;
  let segment = '';
  const base = {material_id: MID, content_id: MID, filename: 'sample.mp4', title: '条件概率 · 合成视频界面样例',
    source_kind: 'video', source_url: '', mime: 'video/mp4', render_mode: 'video', cover_url: '', duration_seconds: 240,
    status: 'ready', progress: 100, error_code: '', error_detail: '', created_at: 1, updated_at: 2, last_opened_at: 2,
    size_bytes: 800, unit_count: 1, collections: [], unit: 'segment', byte_size: 800, char_count: 200,
    has_raw_view: false, annotation_count: 0, outline: [], outline_text: '', unit_refs: [{locator:1,title:'0:01',source_href:'#t=1'}]};
  const material = () => ({...base, revision, extractor: revision===1 ? 'media-pending' : 'imported-captions'});
  const status = () => ({revision, model_ready: false, dependencies_ready: true, download_bytes: 486212372,
    job: stage ? {id: String(id), state: stage, completed: stage==='transcribing'?120:0,total:stage==='transcribing'?240:null,unit:'seconds',error:stage==='failed'?'video_download_failed':null,warnings:[]} : null});
  await context.route('**/api/**', async route => {
    const pathname = new URL(route.request().url()).pathname;
    const json = (data: unknown) => route.fulfill({json:data});
    if(pathname===`/api/reading/workspaces/${WID}`) return json({workspace:{workspace_id:WID,title:base.title,description:'Synthetic UI fixture',active_material_id:MID,created_at:1,updated_at:2,tabs:[{material:material(),tab_order:0,pinned:false,opened:true,added_at:1}]},sessions:[]});
    if(pathname===`/api/reading/workspaces/${WID}/sessions`) return json({sessions:[]});
    if(pathname===`/api/reading/materials/${MID}`) return json(material());
    if(pathname.endsWith('/local-transcription')) { if(route.request().method()==='POST'){stage='transcribing';id++;} return json(status()); }
    if(pathname.endsWith('/cancel')) {stage='cancelled';return json(status());}
    if(pathname.endsWith('/timed-subtitles')) {revision++;segment='条件概率以已经发生的事件为条件。';return json({revision,segments:1});}
    if(pathname.endsWith('/transcript')) return json({material_id:MID,revision,unit_count:1,truncated:false,segments:[{locator:1,title:'0:01',source_href:'#t=1',text:segment||'[Transcript unavailable for this video.]'}]});
    if(pathname.endsWith('/annotations')||pathname.endsWith('/bookmarks')||pathname==='/api/reading/extensions') return json([]);
    if(pathname.endsWith('/position')) return json({locator:1,progress:0,updated_at:2});
    if(pathname.endsWith('/raw')) return route.fulfill({status:200,contentType:'video/mp4',body:''});
    return route.fallback();
  });
  return {fail:()=>{stage='failed';id++;},revision:()=>revision};
}

for(const theme of ['dark','light','study','glacier','snow']) for(const language of ['zh','en']) for(const width of [390,1440]) {
  test(`${theme}-${language}-${width}: transcript tools, cancel, resume and subtitle import`, async ({page,context})=>{
    await page.setViewportSize({width,height:width===390?844:1000});
    await page.emulateMedia({reducedMotion:width===390?'reduce':'no-preference'});
    const fixture=await videoFixture(context,theme,language);
    const label=(zh:string,en:string)=>language==='zh'?zh:en;
    const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
    await page.goto(`/learning/reading/${WID}`);
    const tools=page.locator('[data-video-tools]');await expect(tools).toBeVisible();
    await expect(tools.getByRole('button',{name:label('提取要点','Extract key points')})).toBeDisabled();
    await tools.getByRole('button',{name:label('字幕与转录','Subtitles & transcription')}).click();
    await expect(tools).toContainText('464 MB');
    const directory=process.env.R65_CAPTURE_DIR!;await mkdir(directory,{recursive:true});
    const shot=async(name:string)=>{expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.screenshot({path:`${directory}/${theme}-${language}-${width}-${name}.png`,fullPage:true});};
    await shot('subtitle-options');
    await tools.getByRole('button',{name:label('本地转录','Transcribe locally'),exact:true}).click();
    await expect(tools.getByRole('progressbar')).toHaveAttribute('value','50');
    await shot('transcribing');
    await tools.getByRole('button',{name:label('取消','Cancel'),exact:true}).click();
    await expect(tools).toContainText(label('转录已停止','Transcription stopped'));
    await page.goto('/learning/reading');await page.goto(`/learning/reading/${WID}`);
    await expect(tools).toContainText(label('转录已停止','Transcription stopped'));
    await tools.getByRole('button',{name:label('字幕与转录','Subtitles & transcription')}).click();
    await tools.getByRole('button',{name:label('继续转录','Resume transcription'),exact:true}).click();
    await expect(tools.getByRole('progressbar')).toHaveAttribute('value','50');
    await tools.getByRole('button',{name:label('取消','Cancel'),exact:true}).click();
    await tools.locator('input[type=file]').setInputFiles({name:'lesson.srt',mimeType:'text/plain',buffer:Buffer.from('1\n00:00:01,000 --> 00:00:04,000\n条件概率以已经发生的事件为条件。')});
    await expect.poll(fixture.revision).toBe(2);
    await expect(tools.getByRole('button',{name:label('提取要点','Extract key points')})).toBeEnabled();
    await expect(page.getByTestId('media-caption-current')).toHaveText('0:01条件概率以已经发生的事件为条件。');
    await shot('subtitles-ready');
    fixture.fail();await page.reload();
    await expect(tools.getByRole('alert')).toContainText(label('未能获取音频','Audio could not be fetched'));
    await shot('download-error');
    expect(errors).toEqual([]);
  });
}
