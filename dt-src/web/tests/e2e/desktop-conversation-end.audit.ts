import fs from "node:fs";
import path from "node:path";
import { expect, test } from "@playwright/test";

// Exercise the production cascade with a fixed-size scrollport. The composer
// sits outside it. The owl overlaps the scrollport by 60px on Windows.
const css = fs.readFileSync(path.join(process.cwd(), "app/globals.css"), "utf8");

for (const pet of ["on", "off"]) {
  for (const portHeight of [393, 546]) {
    test(`desktop conversation end stays readable, pet ${pet}, port ${portHeight}`, async ({ page }) => {
      await page.setViewportSize({ width: 1093, height: 768 });
      await page.setContent(`
        <html data-desktop-shell="true" data-desktop-platform="win32"><body>
        <section data-has-messages="true" data-composer-pet="${pet}">
          <div data-chat-scroll-root="true" style="height:${portHeight}px;box-sizing:border-box;overflow:auto;padding-bottom:112px;scroll-padding-bottom:128px">
            <div data-chat-column="true">
              <div data-chat-message-role="assistant">
                <div style="height:900px"></div>
                <p id="verification" style="margin:0;height:36px">3 × 5 + 7 = 22</p>
                <div style="height:142px"></div>
              </div>
              <div data-chat-scroll-end="true" style="margin-top:32px"></div>
            </div>
          </div>
          <div class="dt-composer-surface">Follow up</div>
        </section>
        </body></html>
      `);
      await page.addStyleTag({ content: css.replace(/^@import[^;]*;/gm, "") });
      const measurements = await page.evaluate(() => {
        const port = document.querySelector<HTMLElement>("[data-chat-scroll-root]")!;
        port.scrollTop = port.scrollHeight;
        const rect = port.getBoundingClientRect();
        const last = port.querySelector("[data-chat-message-role]")!.getBoundingClientRect();
        return {
          tail: rect.bottom - last.bottom,
          line: document.getElementById("verification")!.getBoundingClientRect().top - rect.top,
          focusPadding: parseFloat(getComputedStyle(port).scrollPaddingBottom),
        };
      });
      expect(measurements.line).toBeGreaterThanOrEqual(0);
      expect(measurements.tail).toBeGreaterThanOrEqual(pet === "on" ? 68 : 24);
      expect(measurements.tail).toBeLessThanOrEqual(112);
      expect(measurements.focusPadding).toBeGreaterThanOrEqual(112);

      // A visual at the end needs more clearance. Earlier cards must not
      // consume space below the final text answer.
      const card = await page.evaluate(() => {
        const port = document.querySelector<HTMLElement>("[data-chat-scroll-root]")!;
        const last = port.querySelector("[data-chat-message-role]")!;
        const frame = document.createElement("iframe");
        frame.title = "Interactive figure";
        last.append(frame);
        port.scrollTop = port.scrollHeight;
        const clearance = port.getBoundingClientRect().bottom - frame.getBoundingClientRect().bottom;
        const answer = document.createElement("div");
        answer.dataset.chatMessageRole = "assistant";
        answer.textContent = "Checked";
        last.after(answer);
        port.scrollTop = port.scrollHeight;
        return {
          clearance,
          following: port.getBoundingClientRect().bottom - answer.getBoundingClientRect().bottom,
        };
      });
      expect(card.clearance).toBeGreaterThanOrEqual(112);
      expect(card.following).toBe(measurements.tail);
    });
  }
}
