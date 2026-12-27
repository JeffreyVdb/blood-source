// What somebody waits for on the pages that show files, in Chrome. Called by measure.py.
import { launch, openTab, visit } from "./browser.mjs";

const { address } = JSON.parse(process.argv[2]);
const TIMES = 7;
const middle = (all) => [...all].sort((a, b) => a - b)[all.length >> 1];
const rows = [];
const add = (name, all) =>
  rows.push(
    `| ${name} | ${middle(all).toFixed(0)} ms | ${Math.max(...all).toFixed(0)} ms |`,
  );

/** Goes on when `found` is true after something has changed, and that has been drawn. */
const tools = () => {
  window.until = (found, act) =>
    new Promise((resolve) => {
      const begin = performance.now();
      const look = () => {
        if (!found()) return;
        observer.disconnect();
        requestAnimationFrame(() =>
          setTimeout(() => resolve(performance.now() - begin)),
        );
      };
      const observer = new MutationObserver(look);
      observer.observe(document, {
        childList: true,
        subtree: true,
        attributes: true,
      });
      act();
      look();
    });
};

const crumb = "document.querySelector('.crumb-last')?.textContent";
const go = (page, link, done) =>
  page.evaluate(
    ([link, done]) =>
      window.until(new Function(`return ${done}`), () =>
        [...document.querySelectorAll("a")]
          .find((a) => a.textContent.trim() === link)
          .click(),
      ),
    [link, done],
  );

/** Goes through the page at `speed` pixels a frame. Says how long each frame took. */
const scroll = (page, speed, frames) =>
  page.evaluate(
    ([speed, frames]) =>
      new Promise((resolve) => {
        const took = [];
        let before = performance.now();
        const step = (now) => {
          took.push(now - before);
          before = now;
          if (took.length > frames) return resolve(took.slice(1));
          window.scrollBy(0, speed);
          requestAnimationFrame(step);
        };
        requestAnimationFrame(step);
      }),
    [speed, frames],
  );

const browser = await launch();
try {
  const times = {
    file: [],
    pointed: [],
    next: [],
    long: [],
    t: [],
    wide: [],
    whole: [],
    blame: [],
  };
  const src = "/ada/measured/src/branch/main";
  for (let time = 0; time < TIMES; time += 1) {
    const page = await openTab(browser, { address });
    await page.addInitScript(tools);
    await visit(page, src);
    await page
      .locator(".tree")
      .getByRole("link", { name: "convert.c", exact: true })
      .waitFor();
    times.file.push(
      await go(
        page,
        "convert.c",
        `${crumb} === 'convert.c' && document.querySelector('.lines i')`,
      ),
    );
    // Its neighbour in the tree, after the arrow key has rested on it.
    await page.getByRole("tree").focus();
    await page.keyboard.press("ArrowDown");
    await page.waitForTimeout(400);
    times.next.push(
      await page.evaluate(() => {
        const was = document.querySelector(".crumb-last").textContent;
        return window.until(
          () => document.querySelector(".crumb-last")?.textContent !== was,
          () =>
            document
              .querySelector("[role=tree]")
              .dispatchEvent(
                new KeyboardEvent("keydown", {
                  key: "Enter",
                  bubbles: true,
                  cancelable: true,
                }),
              ),
        );
      }),
    );
    await visit(page, src);
    times.t.push(
      await go(
        page,
        "t",
        `${crumb} === 't' && document.querySelector('.tree td')`,
      ),
    );
    await visit(page, "/ada/showcase/src/branch/main/src");
    times.long.push(
      await go(
        page,
        "long.blood",
        `${crumb} === 'long.blood' && document.querySelector('.lines i')`,
      ),
    );
    await visit(page, "/ada/wide");
    const begin = performance.now();
    times.wide.push(
      await go(
        page,
        "all",
        `${crumb} === 'all' && document.querySelector('.tree td')`,
      ),
    );
    await page.waitForFunction(
      () => document.querySelectorAll(".tree tbody tr").length === 10_001,
      undefined,
      { polling: 20 },
    );
    times.whole.push(performance.now() - begin);
    await visit(page, `${src}/convert.c`);
    times.blame.push(
      await go(page, "Blame", "document.querySelector('.piece')"),
    );
    await page.context().close();
  }
  add("A click on `convert.c` (2,062 lines), not fetched before", times.file);
  add("The next file in the tree, by keyboard", times.next);
  add("A click on a file of 50,404 lines, not fetched before", times.long);
  add("A click on `t/` (1,204 entries), not fetched before", times.t);
  add(
    "A click on a directory of 10,000 entries, not fetched before",
    times.wide,
  );
  add("The same, until all 10,000 rows are in the page", times.whole);
  add("A click on Blame of `convert.c`", times.blame);

  const page = await openTab(browser, { address });
  console.log(
    "\n| Scrolling, 120 frames | Median frame | 95% | Worst |\n|---|---|---|---|",
  );
  for (const [name, path] of [
    ["50,404 lines", "/ada/showcase/src/branch/main/src/long.blood"],
    [
      "Blame of `diff.c`, 7,853 lines",
      "/ada/measured/blame/branch/main/diff.c",
    ],
    ["A directory of 10,000 entries", "/ada/wide/src/branch/main/all"],
  ]) {
    await visit(page, path);
    for (const [how, speed] of [
      ["", 400],
      [", far in one go", 8000],
    ]) {
      await page.evaluate(() => window.scrollTo(0, 0));
      const took = (await scroll(page, speed, 120)).sort((a, b) => a - b);
      console.log(
        `| ${name}${how} | ${took[60].toFixed(1)} ms | ${took[114].toFixed(1)} ms | ${took[119].toFixed(1)} ms |`,
      );
    }
  }
} finally {
  await browser.close();
}
console.log(
  "\n| In Chrome, until it is drawn | Median | Worst |\n|---|---|---|",
);
console.log(rows.join("\n"));
