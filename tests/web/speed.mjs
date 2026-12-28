// What somebody waits for must stay short. These tests run alone, after all others, on ada/atlas with
// 60,000 files and on a file of 50,404 lines. The limits leave room for a slow machine in CI: they
// catch what becomes several times slower, and docs/PERFORMANCE.md has what was measured.
import assert from "node:assert/strict";
import http from "node:http";
import { after, before, describe, it } from "node:test";
import { launch, openTab, visit } from "./browser.mjs";

const { address, people } = JSON.parse(process.env.EXAMPLE);
const PAGE = "/api/blood-source/v1/page";
const LONG = "/ada/showcase/src/branch/main/src/long.blood";
const TIMES = 7;
let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

const middle = (all) => [...all].sort((a, b) => a - b)[all.length >> 1];

function within(what, value, limit, unit) {
  console.log(`    ${what}: ${value.toFixed(1)} ${unit}, at most ${limit}`);
  assert.ok(
    value <= limit,
    `${what}: ${value.toFixed(1)} ${unit}, more than ${limit}`,
  );
}

async function inTab(options, work) {
  const page = await openTab(browser, { address, ...options });
  try {
    await work(page);
    assert.deepEqual(page.problems, []);
  } finally {
    await page.context().close();
  }
}

/** Clicks a link and says how long it took until `there` was in the page and drawn. */
const follow = ([name, there]) =>
  new Promise((resolve) => {
    const link = [...document.querySelectorAll("main a")].find(
      (a) => a.textContent.trim() === name,
    );
    const begin = performance.now();
    const look = () => {
      if (!document.querySelector(there)) return;
      observer.disconnect();
      requestAnimationFrame(() =>
        setTimeout(() => resolve(performance.now() - begin)),
      );
    };
    const observer = new MutationObserver(look);
    observer.observe(document, { childList: true, subtree: true });
    link.click();
  });

describe("speed", { concurrency: 1 }, () => {
  // Everything that travels: page, answers, scripts, styles, fonts and pictures.
  for (const [what, path, who, most] of [
    ["The start page of a stranger", "/", null, 274],
    // It was 204.0 when Actions came. The rest is room, because a few bytes of dates and names differ each time.
    ["The first page of a repository", "/ada/atlas", null, 208],
    ["A file of 50,404 lines", LONG, null, 290],
  ])
    it(`${what} is small`, { timeout: 60_000 }, () =>
      inTab({ cookie: who && people[who].cookie }, async (page) => {
        const wire = await page.context().newCDPSession(page);
        let bytes = 0;
        wire.on(
          "Network.loadingFinished",
          (e) => (bytes += e.encodedDataLength),
        );
        await wire.send("Network.enable");
        await visit(page, path);
        within(what, bytes / 1024, most, "KB");
      }),
    );

  it(
    "shows the first page of a repository soon",
    { timeout: 60_000 },
    async () => {
      const all = [];
      for (let time = 0; time < TIMES; time += 1)
        await inTab({}, async (page) => {
          await page.addInitScript(() => {
            new MutationObserver(() => {
              if (!window.shownAt && document.querySelector(".tree tbody tr"))
                requestAnimationFrame(() =>
                  setTimeout(() => (window.shownAt ??= performance.now())),
                );
            }).observe(document, { childList: true, subtree: true });
          });
          await visit(page, "/ada/atlas");
          const at = await page.waitForFunction(() => window.shownAt);
          all.push(await at.jsonValue());
        });
      within("First visit until the files are drawn", middle(all), 500, "ms");
    },
  );

  it("goes from page to page at once", { timeout: 60_000 }, () =>
    inTab({}, async (page) => {
      const cold = [];
      const pointed = [];
      for (let time = 0; time < TIMES; time += 1) {
        await visit(page, "/ada/engine");
        cold.push(await page.evaluate(follow, ["Makefile", ".lines"]));
        await visit(page, "/ada/engine");
        await page.getByRole("link", { name: "Makefile", exact: true }).hover();
        await page.waitForLoadState("networkidle");
        pointed.push(await page.evaluate(follow, ["Makefile", ".lines"]));
      }
      within("A click on a file", middle(cold), 200, "ms");
      within(
        "The same after the pointer rested on it",
        middle(pointed),
        100,
        "ms",
      );
    }),
  );

  it("scrolls through a long file smoothly", { timeout: 60_000 }, () =>
    inTab({}, async (page) => {
      await visit(page, LONG);
      const frames = await page.evaluate(
        () =>
          new Promise((resolve) => {
            const all = [];
            let last;
            const step = (now) => {
              if (last !== undefined) all.push(now - last);
              last = now;
              if (all.length === 120) return resolve(all);
              scrollBy(0, 1500);
              requestAnimationFrame(step);
            };
            requestAnimationFrame(step);
          }),
      );
      const sorted = frames.sort((a, b) => a - b);
      within("A frame, median", middle(frames), 34, "ms");
      within(
        "A frame, 95%",
        sorted[Math.floor(sorted.length * 0.95)],
        100,
        "ms",
      );
      // What is on the screen is there, and not a blank.
      const seen = await page.evaluate(() => {
        const box = document.querySelector(".lines").getBoundingClientRect();
        return document
          .elementsFromPoint(box.left + 200, innerHeight / 2)
          .some((e) => e.closest(".block")?.textContent.trim());
      });
      assert.ok(seen, "there is no text in the middle of the screen");
    }),
  );

  for (const [what, path, limit] of [
    ["The first page of a repository of 60,000 files", "/ada/atlas", 10],
    ["A file", "/ada/engine/src/branch/main/Makefile", 10],
    ["A file of 50,404 lines", LONG, 30],
    ["The start page", "/", 30],
  ])
    it(`answers quickly: ${what}`, { timeout: 60_000 }, async () => {
      const agent = new http.Agent({ keepAlive: true, maxSockets: 1 });
      const ask = () =>
        new Promise((resolve, reject) => {
          const begin = performance.now();
          http
            .get(
              address + PAGE + path,
              { agent, headers: { "accept-encoding": "br, gzip" } },
              (r) => {
                assert.equal(r.statusCode, 200);
                r.resume().on("end", () => resolve(performance.now() - begin));
              },
            )
            .on("error", reject);
        });
      await ask();
      const all = [];
      for (let time = 0; time < 60; time += 1) all.push(await ask());
      agent.destroy();
      within(`${what}, median`, middle(all), limit, "ms");
    });
});
