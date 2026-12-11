import { expect, test, type Page } from "@playwright/test";
import { writeFile } from "node:fs/promises";
import { mockUiRuntime } from "./fixtures/ui-runtime";

async function visiblePanel(page: Page, label: string) {
  const panel = page.getByRole("group", { name: label, exact: true });
  await expect(panel).toBeVisible();
  // An element's bounding box alone does not prove it can be reached through a clipped ancestor.
  await expect.poll(async () => panel.evaluate(node => {
    const box=node.getBoundingClientRect();
    return box.top>=0 && box.left>=0 && box.bottom<=innerHeight+1 && box.right<=innerWidth+1;
  }), {timeout:2500}).toBe(true);
  return panel;
}

for (const [theme, lang, width, height] of [
  ["glacier", "zh", 1080, 490], ["study", "zh", 390, 540],
  ["dark", "en", 1440, 900], ["snow", "en", 390, 490], ["light", "zh", 1440, 650],
] as const) {
  test("All four Solve choices are reachable • "+theme, async ({page,context},info)=>{
    await page.setViewportSize({width,height});
    await page.emulateMedia({reducedMotion: lang==="en" ? "reduce":"no-preference"});
    await mockUiRuntime(context,{theme,language:lang});
    await page.goto("/chat");
    const title=lang==="zh"?"解题":"Solve";
    const trigger=page.getByRole("button",{name:title,exact:true});
    await trigger.click();
    const raw=page.getByRole("group",{name:title,exact:true});
    await expect(raw.getByRole("button")).toHaveCount(4);
    await page.evaluate(()=>document.fonts.ready);
    if (process.env.DT_STARTER_BEFORE) {
      await page.screenshot({path:info.outputPath("before.png"),animations:"disabled"});
      const data=await raw.evaluate(el=>({bottom:el.getBoundingClientRect().bottom,height:innerHeight,
        last:el.querySelector("button:last-of-type")?.textContent,rows:[...el.querySelectorAll("button")].map(b=>{const r=b.getBoundingClientRect();return {label:b.textContent,top:r.top,bottom:r.bottom}})}));
      await writeFile(process.env.DT_STARTER_BEFORE,JSON.stringify(data));
    }
    const panel=await visiblePanel(page,title);
    const last=panel.getByRole("button").last();
    await last.scrollIntoViewIfNeeded();
    const r=await last.boundingBox();expect(r).toBeTruthy();
    expect(await last.evaluate(b=>{const r=b.getBoundingClientRect();return b.contains(document.elementFromPoint(r.x+r.width/2,r.bottom-3))})).toBe(true);
    await page.screenshot({path:info.outputPath("open.png"),animations:"disabled"});
    await last.click();
    await expect(panel).toHaveCount(0);
    await expect(page.locator(".dt-composer-surface textarea").first()).toHaveValue(lang==="zh"?/至少两种/:/at least two/);
  });
}
test("Long custom starters scroll, follow window resizing, and restore focus",async({page,context})=>{
  await page.setViewportSize({width:1024,height:520});
  await mockUiRuntime(context,{theme:"glacier",language:"zh"});
  const long="先从定义说明这个概念，再给出一个完整的例题及其解答。".repeat(4);
  await page.route(url=>url.pathname==="/api/settings/page-customization",r=>r.fulfill({json:{chat:{
    hidden_modes:[],controls:{skills:true,mcp:true,partners:true,preferences:true,voice:true},starters:{
      solve:Array.from({length:6},(_,n)=>({label:long+String(n+1),prompt:"我的题目 "+(n+1)}))}},learning:{hidden_features:[]}}}));
  await page.goto("/chat");
  const solve=page.getByRole("button",{name:"解题",exact:true});
  await solve.focus(); await page.keyboard.press("ArrowDown");
  const panel=await visiblePanel(page,"解题");
  await expect(panel.getByRole("button")).toHaveCount(6);
  await expect(panel.getByRole("button").first()).toBeFocused();
  await page.keyboard.press("End");
  const last=panel.getByRole("button").last();
  await expect(last).toBeFocused();await expect(last).toBeInViewport();
  await page.setViewportSize({width:390,height:420});
  await test.info().attach("resized", {body:JSON.stringify(await panel.evaluate(el=>({box:el.getBoundingClientRect().toJSON(),style:el.getAttribute("style"),anchor:document.querySelector(".dt-starter-menu")?.getBoundingClientRect().toJSON(),side:el.getAttribute("data-side")}))),contentType:"application/json"});
  await visiblePanel(page,"解题");
  await page.keyboard.press("Home");await expect(panel.getByRole("button").first()).toBeFocused();
  await page.keyboard.press("Escape");await expect(solve).toBeFocused();await expect(panel).toHaveCount(0);
  await solve.click();await page.getByRole("button",{name:"解题",exact:true}).click();await expect(panel).toHaveCount(0);
});

