// What somebody waits for on the pages about people, in Chrome. Called by measure.py --people.
import { launch, openTab } from "./browser.mjs";

const { address, cookie } = JSON.parse(process.argv[2]);
const TIMES = 11;
const middle = (all) => all.sort((a, b) => a - b)[all.length >> 1];

/** Notes when the rows, or the cells of the heat map, are first in the page and drawn. */
const watch = () => {
  const look = () => {
    const here = location.pathname === "/finn" ? ".heat-vessel" : ".rows li";
    if (window.shownAt || !document.querySelector(here)) return;
    requestAnimationFrame(() =>
      setTimeout(() => (window.shownAt ??= performance.now())),
    );
  };
  new MutationObserver(look).observe(document, {
    childList: true,
    subtree: true,
  });
};

/** Clicks the link to `to` and waits until `what` is there and drawn. */
const follow = ([to, what]) =>
  new Promise((resolve) => {
    const begin = performance.now();
    const look = () => {
      if (location.pathname !== to || !document.querySelector(what)) return;
      observer.disconnect();
      requestAnimationFrame(() =>
        setTimeout(() => resolve(performance.now() - begin)),
      );
    };
    const observer = new MutationObserver(look);
    observer.observe(document, { childList: true, subtree: true });
    document.querySelector(`a[href="${to}"]`).click();
  });

const rows = new Map();
const note = (name, ms) => rows.set(name, [...(rows.get(name) ?? []), ms]);
const browser = await launch();
try {
  for (let time = 0; time < TIMES; time += 1) {
    for (const [name, path] of [
      ["The start page", "/"],
      ["Exploring", "/explore/repos"],
      ["A profile with its heat map", "/finn"],
    ]) {
      const page = await openTab(browser, { address, cookie });
      await page.addInitScript(watch);
      for (const when of ["nothing in the browser", "opened again"]) {
        await page.goto(path);
        const shown = await page.waitForFunction(() => window.shownAt);
        note(`${name}, ${when}`, await shown.jsonValue());
      }
      if (path === "/")
        note(
          "A click from the start page to exploring",
          await page.evaluate(follow, [
            "/explore/repos",
            'a[href="/explore/users"]',
          ]),
        );
      await page.context().close();
    }
  }
} finally {
  await browser.close();
}
console.log(
  "\n| In Chrome, until it is drawn | Median | Worst |\n|---|---|---|",
);
for (const [name, all] of rows)
  console.log(
    `| ${name} | ${middle(all).toFixed(0)} ms | ${Math.max(...all).toFixed(0)} ms |`,
  );
