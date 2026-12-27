// Takes pictures. Called by shoot.py with one argument of JSON.
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { DESKTOP, launch, openTab, PHONE, visit } from "./browser.mjs";

const { address, cookie, paths, out, full, press, widths, longer, rtl } =
  JSON.parse(process.argv[2]);

/** Words of the interface become 40% longer. Code and what people wrote become longer too. */
const lengthen = () => {
  const all = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (all.nextNode()) {
    const text = all.currentNode.data;
    if (!/\p{L}{2}/u.test(text)) continue;
    if (all.currentNode.parentElement.closest("pre, code, kbd, .sr")) continue;
    const more = Math.ceil(text.trim().length * 0.4);
    all.currentNode.data =
      text.trimEnd() + "~".repeat(more).replace(/~{8}/g, "~~~~~~~ ");
  }
};

mkdirSync(out, { recursive: true });
const browser = await launch();
let failed = false;
try {
  await Promise.all(
    paths.flatMap((path) =>
      widths.map(async (width) => {
        const phone = width < 640;
        const size = { ...(phone ? PHONE : DESKTOP), width };
        const page = await openTab(browser, {
          address,
          cookie,
          size,
          touch: phone,
        });
        const response = await visit(page, path);
        for (const key of press) {
          if (key.startsWith("type:")) await page.keyboard.type(key.slice(5));
          else if (key.startsWith("click:"))
            await page.locator(key.slice(6)).first().click();
          else await page.keyboard.press(key);
          await page.waitForTimeout(350);
        }
        if (rtl)
          await page.evaluate(() => (document.documentElement.dir = "rtl"));
        if (longer) await page.evaluate(lengthen);
        const name =
          path.replace(/[^\w.-]+/g, "_").replace(/^_|_$/g, "") || "start";
        const file = join(out, `${name}-${width}.png`);
        await page.screenshot({ path: file, fullPage: full });
        const wide = await page.evaluate(
          () => document.documentElement.scrollWidth > innerWidth,
        );
        if (wide) page.problems.push("the page is wider than the window");
        failed ||= page.problems.length > 0;
        console.log(`${response.status()} ${file}`);
        for (const problem of page.problems) console.log(`    ${problem}`);
        await page.context().close();
      }),
    ),
  );
} finally {
  await browser.close();
}
process.exitCode = failed ? 1 : 0;
