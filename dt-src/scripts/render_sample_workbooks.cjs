/* Local HTML print companion for build_sample_pdfs.py. */
const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");

const fromWeb = createRequire(path.join(__dirname, "..", "web", "package.json"));
const { chromium } = fromWeb("@playwright/test");
const katex = fromWeb("katex");

// Embed the shipped KaTeX fonts so printing also works completely offline.
const katexCssPath = fromWeb.resolve("katex/dist/katex.min.css");
const katexCss = fs.readFileSync(katexCssPath, "utf8").replace(/url\(fonts\/([^)]+)\)/g, (_, name) => {
  const font = fs.readFileSync(path.join(path.dirname(katexCssPath), "fonts", name));
  return "url(data:font/" + path.extname(name).slice(1) + ";base64," + font.toString("base64") + ")";
});
const printCss = [
  "@page { size: 595pt 842pt; margin: 0; }",
  "html, body { margin: 0; padding: 0; }",
  "* { -webkit-print-color-adjust: exact; print-color-adjust: exact; }",
  ".sheet { width: 595pt; height: 842pt; position: relative; overflow: hidden; break-after: page; }",
  ".sheet:last-child { break-after: auto; }",
  ".frame { position: absolute; left: 56pt; top: 54pt; width: 483pt; height: 734pt; }",
  "article { display: flow-root; }",
  ".katex-display { margin: 0; }",
].join("\n");

async function render(page, job, css) {
  const sections = job.pages.map(body => '<section class="sheet"><div class="frame"><article>' +
    body + "</article></div></section>").join("\n");
  const html = "<!doctype html><html lang=" + job.language + "><meta charset=utf-8><style>" +
    css + katexCss + printCss + "</style><body>" + sections + "</body></html>";
  await page.setContent(html);
  for (const equation of await page.locator("[data-latex]").all()) {
    const latex = await equation.getAttribute("data-latex");
    const markup = katex.renderToString(latex, { displayMode: true, output: "html", throwOnError: true });
    await equation.evaluate((el, markup) => { el.innerHTML = markup; }, markup);
    await page.evaluate(() => document.fonts.ready);
    const png = await equation.screenshot({ scale: "device", animations: "disabled" });
    await equation.evaluate((el, data) => {
      const img = new Image();
      img.src = "data:image/png;base64," + data;
      img.style.height = el.dataset.height + "pt";
      img.alt = el.closest(".formula-block").querySelector(".formula-caption").textContent;
      el.replaceWith(img);
      return img.decode();
    }, png.toString("base64"));
  }
  const layout = await page.evaluate(highlight => {
    const articles = [...document.querySelectorAll("article")];
    const intro = articles[0];
    const paragraphs = [...intro.querySelectorAll(":scope > p")];
    const paragraph = paragraphs.find(p => p.textContent.includes(highlight));
    if (!paragraph) throw new Error("Starter highlight is missing from its HTML paragraph");

    // A reader selects this exact text; keep it together across nested bold spans.
    const start = paragraph.textContent.indexOf(highlight);
    const end = start + highlight.length;
    const walker = document.createTreeWalker(paragraph, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    let offset = 0;
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const next = offset + node.length;
      if (start >= offset && start < next) range.setStart(node, start - offset);
      if (end > offset && end <= next) {
        range.setEnd(node, end - offset);
        break;
      }
      offset = next;
    }
    const anchor = document.createElement("span");
    anchor.style.whiteSpace = "nowrap";
    anchor.append(range.extractContents());
    range.insertNode(anchor);

    for (const article of articles) {
      const frame = article.parentElement.getBoundingClientRect();
      // Match the original text box's fit-to-page behavior without dropping text.
      const scale = Math.min(1, frame.width / article.scrollWidth, frame.height / article.scrollHeight);
      // CSS transforms wrap the printed page in a PDF transparency group. Layout
      // zoom fits the same text box while keeping text directly on the page.
      if (scale < 1) {
        article.style.width = frame.width + "px";
        article.style.zoom = String(scale);
      }
    }
    const pause = intro.querySelector(".pause-quote").cloneNode(true);
    pause.querySelector(".pause-label").remove();
    return {
      headings: articles.map(article => article.querySelector("h1").textContent),
      paragraphs: paragraphs.map(p => p.textContent),
      reflection: pause.textContent.trim().replace(/\s+/g, " "),
    };
  }, job.highlight);
  await page.pdf({ path: job.printed, preferCSSPageSize: true, printBackground: true,
    displayHeaderFooter: false, tagged: false, outline: false });
  return layout;
}

async function main() {
  const { jobs, css } = JSON.parse(fs.readFileSync(0, "utf8"));
  const browser = await chromium.launch({ args: ["--disable-background-networking"] });
  try {
    const context = await browser.newContext({
      offline: true, serviceWorkers: "block", deviceScaleFactor: 280 / 96,
      viewport: { width: 900, height: 1150 },
    });
    await context.route(/^https?:/, route => route.abort());
    const page = await context.newPage();
    await page.emulateMedia({ media: "print" });
    const layouts = [];
    for (const job of jobs) layouts.push(await render(page, job, css));
    process.stdout.write(JSON.stringify(layouts));
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
