// What somebody waits for, in Chrome. Called by measure.py.
import { launch, openTab, visit } from "./browser.mjs";

const { address, directory, small } = JSON.parse(process.argv[2]);
const TIMES = 11;
const middle = (all) => all.sort((a, b) => a - b)[all.length >> 1];
const rows = [];
const add = (name, all) =>
  rows.push(
    `| ${name} | ${middle(all).toFixed(0)} ms | ${Math.max(...all).toFixed(0)} ms |`,
  );

/** Notes when the list of files is first in the page, and when it has been drawn. */
const watch = () => {
  const look = () => {
    if (window.shownAt || !document.querySelector(".tree tbody tr")) return;
    requestAnimationFrame(() =>
      setTimeout(() => (window.shownAt ??= performance.now())),
    );
  };
  new MutationObserver(look).observe(document, {
    childList: true,
    subtree: true,
  });
};

/** Clicks a link and waits until the page behind it has been drawn. */
const follow = (name) => {
  const link = [...document.querySelectorAll(".tree a")].find(
    (a) => a.textContent.trim() === name,
  );
  return new Promise((resolve) => {
    const from = location.pathname;
    const begin = performance.now();
    const look = () => {
      if (location.pathname === from || !document.querySelector(".crumb-last"))
        return;
      observer.disconnect();
      requestAnimationFrame(() =>
        setTimeout(() => resolve(performance.now() - begin)),
      );
    };
    const observer = new MutationObserver(look);
    observer.observe(document, { childList: true, subtree: true });
    link.click();
  });
};

const browser = await launch();
try {
  const first = [];
  const again = [];
  const ordinary = [];
  const clicked = [];
  const pointed = [];
  for (let time = 0; time < TIMES; time += 1) {
    const page = await openTab(browser, { address });
    await page.addInitScript(watch);
    for (const list of [first, again]) {
      await visit(page, "/ada/measured");
      list.push(
        await page
          .waitForFunction(() => window.shownAt)
          .then((at) => at.jsonValue()),
      );
    }
    ordinary.push(await page.evaluate(follow, small));
    await visit(page, "/ada/measured");
    clicked.push(await page.evaluate(follow, directory));
    await visit(page, "/ada/measured");
    await page.getByRole("link", { name: directory, exact: true }).hover();
    await page.waitForTimeout(400);
    pointed.push(await page.evaluate(follow, directory));
    await page.context().close();
  }
  add("First visit, nothing in the browser", first);
  add("Opened again", again);
  add(`A click on \`${small}/\`, not fetched before`, ordinary);
  add(`A click on \`${directory}/\`, not fetched before`, clicked);
  add("The same after the pointer has rested on it", pointed);
} finally {
  await browser.close();
}
console.log(
  "\n| In Chrome, until the files are drawn | Median | Worst |\n|---|---|---|",
);
console.log(rows.join("\n"));
