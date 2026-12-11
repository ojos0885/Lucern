import type {LearningBrowserState} from '@/lib/learning-browser';
import {expect,test} from '@playwright/test';
import {mkdir} from 'node:fs/promises';
import {mockUiRuntime} from './fixtures/ui-runtime';

for(const theme of ['dark','light','study','glacier','snow'])for(const language of ['zh','en'])for(const width of [390,1440]){
 test(`${theme}-${language}-${width}: browser layout and native overlay bounds`,async({page,context})=>{
  await page.setViewportSize({width,height:width===390?844:1000});await mockUiRuntime(context,{theme,language});
  await page.addInitScript(()=>{
   let next:(state:LearningBrowserState)=>void=()=>{};const state:LearningBrowserState={url:'',title:'',loading:false,canGoBack:false,canGoForward:false,error:'',network:'direct',video:null};
   (window as unknown as {browserBounds:unknown}).browserBounds=null;
   window.learningBrowser={onState:callback=>{next=callback;return()=>{};},command:async(action,payload)=>{
    if(action==='bounds'){(window as unknown as {browserBounds:unknown}).browserBounds=payload;return{ok:true};}
    if(action==='open'){Object.assign(state,{url:(payload as {url:string}).url,video:{url:'https://www.youtube.com/watch?v=JGeTcRfKgBo',seconds:0}});next(state);}
    return{ok:true,state};
   }};
  });
  const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));await page.goto('/learning/video-browser');
  const root=page.locator('[data-learning-browser]');await expect(root).toBeVisible();
  await root.getByRole('button',{name:language==='zh'?'浏览选项':'Browsing options'}).click();
  await root.getByRole('button',{name:'YouTube',exact:true}).click();
  await expect(root.getByRole('button',{name:language==='zh'?'学习这个视频':'Study this video'})).toBeEnabled();
  await root.getByRole('button',{name:language==='zh'?'浏览器使用方法':'Browser guide'}).click();
  await expect.poll(()=>page.evaluate(()=>Boolean((window as unknown as {browserBounds:unknown}).browserBounds))).toBe(true);
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  const viewport=await page.locator('[data-browser-viewport]').boundingBox();expect(viewport?.width).toBeGreaterThan(200);
  const dir=process.env.R66_CAPTURE_DIR!;await mkdir(dir,{recursive:true});await page.screenshot({path:`${dir}/${theme}-${language}-${width}.png`,fullPage:true});
  await page.evaluate(()=>{const modal=document.createElement('div');modal.role='dialog';modal.style.cssText='position:fixed;inset:20px;background:black';modal.id='overlay-fixture';document.body.append(modal);});
  await expect.poll(()=>page.evaluate(()=>(window as unknown as {browserBounds:unknown}).browserBounds)).toBeNull();
  await page.evaluate(()=>document.getElementById('overlay-fixture')?.remove());
  await expect.poll(()=>page.evaluate(()=>Boolean((window as unknown as {browserBounds:unknown}).browserBounds))).toBe(true);expect(errors).toEqual([]);
 });
}
