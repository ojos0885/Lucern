import { expect, test, type Locator, type Page } from "@playwright/test";
import { mockUiRuntime } from "./fixtures/ui-runtime";

async function clippedEdges(target: Locator) {
  return target.evaluate(node => {
    const box=node.getBoundingClientRect();
    let top=0, bottom=innerHeight, left=0, right=innerWidth;
    for (let p=node.parentElement;p;p=p.parentElement) {
      const css=getComputedStyle(p), frame=p.getBoundingClientRect();
      if (/hidden|clip|auto|scroll/.test(css.overflowY)) {
        top=Math.max(top,frame.top+p.clientTop);bottom=Math.min(bottom,frame.top+p.clientTop+p.clientHeight);
      }
      if (/hidden|clip|auto|scroll/.test(css.overflowX)) {
        left=Math.max(left,frame.left+p.clientLeft);right=Math.min(right,frame.left+p.clientLeft+p.clientWidth);
      }
    }
    const topAt=(fraction:number)=>document.elementFromPoint(box.left+box.width*.5,box.top+box.height*fraction);
    return {top:Math.max(0,top-box.top),bottom:Math.max(0,box.bottom-bottom),
      left:Math.max(0,left-box.left),right:Math.max(0,box.right-right),box:box.toJSON(),
      painted:[.1,.5,.9].every(y=>node.contains(topAt(y)))};
  });
}
async function reachable(target: Locator) {
  await target.scrollIntoViewIfNeeded();
  await expect.poll(async()=>target.evaluate(el=>{
    const b=el.getBoundingClientRect();return el.contains(document.elementFromPoint(b.left+b.width*.5,b.top+b.height*.5));
  })).toBe(true);
}
const cases=[
  ["glacier","classic","zh",1100,480], ["glacier","classic","zh",980,385],
  ["glacier","modern","zh",720,430], ["glacier","modern","zh",1280,720],
  ["study","classic","zh",390,520], ["study","modern","en",1440,900],
  ["dark","classic","en",320,420], ["snow","modern","en",820,540],
  ["light","modern","zh",390,480], ["glacier","classic","en",360,680],
] as const;
for(const [theme,layout,language,width,height] of cases){
  test([theme,layout,language,width,height].join("-"),async({page,context},info)=>{
    await page.setViewportSize({width,height});await mockUiRuntime(context,{theme,language});
    await context.addInitScript(l=>localStorage.setItem("deeptutor.ui-layout",l),layout);
    await page.goto("/chat",{waitUntil:"domcontentloaded"});
    const heading=page.locator(".dt-learning-start h1");await expect(heading).toBeVisible();
    await page.evaluate(()=>document.fonts.ready);
    await expect(page.locator(".dt-starter-tab").first()).toBeVisible();
    const finished=await clippedEdges(heading);
    await info.attach("heading-bounds",{body:JSON.stringify(finished),contentType:"application/json"});
    if(process.env.DT_LAYOUT_BASELINE || theme==="glacier"&&layout==="classic"&&width===980) {
      await page.screenshot({path:info.outputPath("home.png"),animations:"disabled"});
    }
    await expect.poll(async()=>{
      const edges=await clippedEdges(heading);
      return Math.max(edges.top,edges.bottom,edges.left,edges.right);
    },{timeout:1800}).toBeLessThanOrEqual(1);
    await expect.poll(async()=>(await clippedEdges(heading)).painted).toBe(true);
    const text=page.locator(".dt-composer-surface textarea").first();
    await reachable(text);await text.fill("概率统计\n".repeat(5));
    await expect(text).toHaveValue(/概率统计/);
    const trigger=page.getByRole("button",{name:language==="zh"?"解题":"Solve",exact:true});
    await reachable(trigger);await trigger.click();
    const group=page.getByRole("group",{name:language==="zh"?"解题":"Solve",exact:true});
    await reachable(group.getByRole("button").last());await page.keyboard.press("End");await page.keyboard.press("Escape");
    await expect(group).toHaveCount(0);
    await page.setViewportSize({width:Math.min(width,720),height:400});
    await heading.scrollIntoViewIfNeeded();
    await expect.poll(async()=>(await clippedEdges(heading)).painted).toBe(true);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  });
}

