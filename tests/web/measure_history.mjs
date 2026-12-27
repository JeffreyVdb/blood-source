// How smooth long histories and diffs are, in Chrome. Called by measure_history.py.
import { launch, openTab, visit } from "./browser.mjs";

const { address, commit, old, new: recent } = JSON.parse(process.argv[2]);
const COMMITS = 10_000;
const TIMES = 7;
const middle = (all) => [...all].sort((a, b) => a - b)[all.length >> 1];

/** Scrolls by a part of the window in every frame, and gives the time between frames. */
const scroll = ({ frames, by }) =>
  new Promise((resolve) => {
    const times = [];
    let last = performance.now();
    let left = frames;
    const step = (now) => {
      times.push(now - last);
      last = now;
      if (--left < 0) return resolve(times.slice(1));
      scrollBy({ top: by, behavior: "instant" });
      requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  });

/** Clicks what is found and waits until the page has something else and has drawn it. */
const follow = ([from, to]) =>
  new Promise((resolve) => {
    const begin = performance.now();
    const look = () => {
      if (!document.querySelector(to)) return;
      observer.disconnect();
      requestAnimationFrame(() =>
        setTimeout(() => resolve(performance.now() - begin)),
      );
    };
    const observer = new MutationObserver(look);
    observer.observe(document, { childList: true, subtree: true });
    document.querySelector(from).click();
  });

const smooth = async (page, name, by) => {
  const times = (await page.evaluate(scroll, { frames: 300, by })).sort(
    (a, b) => a - b,
  );
  console.log(
    `| ${name} | ${middle(times).toFixed(1)} ms | ${times[Math.floor(times.length * 0.95)].toFixed(1)} ms | ${times.at(-1).toFixed(0)} ms |`,
  );
};

const browser = await launch();
try {
  const page = await openTab(browser, { address });
  const at = "/ada/measured";
  const opened = { history: [], commit: [] };
  for (let time = 0; time < TIMES; time += 1) {
    const fresh = await openTab(browser, { address });
    await visit(fresh, at);
    opened.history.push(
      await fresh.evaluate(follow, [
        `a[href="${at}/commits/branch/main"]`,
        ".commit-row",
      ]),
    );
    await visit(fresh, `${at}/commits/commit/${commit}`);
    opened.commit.push(
      await fresh.evaluate(follow, [
        `a[href="${at}/commit/${commit}"]`,
        ".diff-file pre",
      ]),
    );
    await fresh.context().close();
  }
  console.log(
    "\n| In Chrome, a click until it is drawn, not fetched before | Median | Worst |\n|---|---|---|",
  );
  for (const [name, all] of [
    ["The history of `main`", opened.history],
    ["A commit of it, with its diff", opened.commit],
  ])
    console.log(
      `| ${name} | ${middle(all).toFixed(0)} ms | ${Math.max(...all).toFixed(0)} ms |`,
    );

  console.log(
    "\n| In Chrome, time between frames while scrolling | Median | 95% | Worst |\n|---|---|---|---|",
  );
  await visit(page, `${at}/commits/branch/main`);
  const count = () => page.locator(".commit-row").count();
  while ((await count()) < COMMITS) {
    const before = await count();
    await page.evaluate(() => scrollTo(0, document.body.scrollHeight));
    await page.waitForFunction(
      (before) => document.querySelectorAll(".commit-row").length > before,
      before,
      { timeout: 10_000 },
    );
  }
  await page.evaluate(() => scrollTo(0, 0));
  await page.waitForTimeout(300);
  await smooth(
    page,
    `${(await count()).toLocaleString("en-GB")} commits, 600 pixels a frame`,
    600,
  );

  await visit(page, `${at}/compare/${old}...${recent}`);
  await page.locator(".diff-file pre").first().waitFor({ timeout: 60_000 });
  await page.waitForTimeout(1500);
  const words = await page.locator(".diff-tools h2").innerText();
  await smooth(
    page,
    `\`${old}...${recent}\`, ${words}, 600 pixels a frame`,
    600,
  );
  for (const problem of page.problems) console.error(problem);
} finally {
  await browser.close();
}
