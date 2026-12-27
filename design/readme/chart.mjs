#!/usr/bin/env node
// Makes docs/screenshots/benchmark.png from bench/results/summary.json: node design/readme/chart.mjs
// It needs Chrome and the packages of web/.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { launch } from "../../tests/web/browser.mjs";

const root = fileURLToPath(new URL("../..", import.meta.url));
const { numbers } = JSON.parse(
  readFileSync(join(root, "bench/results/summary.json"), "utf8"),
);
const ms = (n) => `${Math.round(n)} ms`;
const seconds = (n) => `${(n / 1000).toFixed(1)} s`;
const time = (n) => (n < 1000 ? ms(n) : seconds(n));
const megabytes = (n) => `${n < 1e7 ? (n / 1e6).toFixed(1) : Math.round(n / 1e6)} MB`;
// The third is there because we are worse in it, and the last because the others are as good or better.
const panels = [
  ["Memory, idle", "after the start", "idle_memory_bytes", megabytes],
  ["Memory, under load", "16 visitors at once", "load_memory_bytes", megabytes],
  ["The same, our page cache off", "we use twice as much", "load_memory_nocache_bytes", megabytes],
  ["A small push", "over HTTP", "push_ms", ms],
  ["Page of git/git", "our page cache off", "home_server_nocache_ms", ms],
  ["The same, after a push", "until it is complete", "after_push_home_server_ms", time],
  ["In a browser, first visit", "equal here, slower on arm64", "home_first_visit_ms", ms],
].map(([title, note, key, say]) => {
  const of = numbers[key].amd64;
  const most = Math.max(...Object.values(of).map((v) => v.median));
  return {
    title,
    note,
    rows: [
      ["Blood Source", "blood-source"],
      ["Forgejo", "forgejo"],
      ["Gitea", "gitea"],
    ].map(([name, id]) => ({
      name,
      ours: id === "blood-source",
      share: of[id].median / most,
      value: say(of[id].median),
    })),
  };
});

const browser = await launch();
try {
  const page = await browser.newPage({
    viewport: { width: 1600, height: 800 },
    deviceScaleFactor: 1.5,
  });
  await page.goto(pathToFileURL(join(root, "design/readme/chart.html")).href);
  await page.evaluate((panels) => {
    const add = (parent, tag, text = "", name = "") => {
      const made = document.createElement(tag);
      made.textContent = text;
      made.className = name;
      return parent.appendChild(made);
    };
    document.querySelector("h1").textContent =
      "Light on memory, quick to answer";
    document.querySelector("p").textContent =
      "Shorter bars are better. Medians of 5 rounds on x86-64, 27 December 2026.";
    for (const { title, note, rows } of panels) {
      const measure = add(document.querySelector(".measures"), "section", "", "measure");
      const what = add(measure, "div", "", "what");
      add(what, "h2", title);
      add(what, "div", note, "note");
      for (const { name, ours, share, value } of rows) {
        const own = ours ? " ours" : "";
        add(measure, "div", name, `name${own}`);
        const plot = add(measure, "div", "", `plot${own}`);
        add(plot, "div", "", "bar").style.width = `${share * 680}px`;
        add(plot, "span", value, "value");
      }
    }
    return document.fonts.ready;
  }, panels);
  const out = join(root, "docs/screenshots/benchmark.png");
  await page.locator("main").screenshot({ path: out });
  console.log(out);
} finally {
  await browser.close();
}
