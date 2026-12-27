// Opens pages in Chromium as somebody would, and notes when their content has been drawn.
//
//   browser.mjs '{"address": …, "pages": [{"name", "path", "first", "last", "times"}], "mode": "time"}'
//
// "time" opens each page in a new profile and once more, "once" only once, "requests" writes down which requests a page
// makes on a server that has seen it before. The answer is one line of JSON.
import { existsSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(new URL("../web/package.json", import.meta.url));
const { chromium } = require("playwright-core");
const { address, pages, mode } = JSON.parse(process.argv[2]);

// Runs in the page before anything of it. It looks once in each frame, for all three alike.
const watch = ({ first, last, times }) => {
  const seen = (window.benchSeen = {});
  const note = (name) => {
    seen[name] = -1;
    // The frame that shows it has been handed over when the task after it runs.
    requestAnimationFrame(() =>
      setTimeout(() => {
        seen[name] = performance.now();
      }),
    );
  };
  new PerformanceObserver((list) => {
    for (const entry of list.getEntries()) seen.largest = entry.startTime;
  }).observe({ type: "largest-contentful-paint", buffered: true });
  const look = () => {
    const text = document.body?.textContent ?? "";
    if (seen.first === undefined && text.includes(first)) note("first");
    if (
      seen.complete === undefined &&
      last &&
      text.includes(last) &&
      document.querySelectorAll("time, relative-time").length >= times
    )
      note("complete");
    if (seen.first === undefined || (last && seen.complete === undefined))
      requestAnimationFrame(look);
  };
  requestAnimationFrame(look);
};

const STATIC = /javascript|css|font|image|manifest/;

async function open(browser, page, again) {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    locale: "en-GB",
    timezoneId: "UTC",
  });
  const tab = await context.newPage();
  tab.setDefaultTimeout(60_000);
  await tab.addInitScript(watch, page);
  const wire = await context.newCDPSession(tab);
  await wire.send("Network.enable");
  let running = [];
  const waiting = new Map();
  let last = Date.now();
  const byId = new Map();
  wire.on("Network.requestWillBeSent", (event) => {
    if (!event.request.url.startsWith("http")) return;
    const request = { url: event.request.url, bytes: 0, method: event.request.method };
    byId.set(event.requestId, request);
    running.push(request);
    waiting.set(event.requestId, request.url);
    last = Date.now();
  });
  wire.on("Network.responseReceived", (event) => {
    const request = byId.get(event.requestId);
    if (!request) return;
    request.status = event.response.status;
    request.type = event.response.headers["Content-Type"] ?? event.response.headers["content-type"] ?? event.response.mimeType;
    request.kept = event.response.fromDiskCache || request.kept;
  });
  wire.on("Network.requestServedFromCache", (event) => {
    if (byId.has(event.requestId)) byId.get(event.requestId).kept = true;
  });
  wire.on("Network.loadingFinished", (event) => {
    if (byId.has(event.requestId)) byId.get(event.requestId).bytes = event.encodedDataLength;
    waiting.delete(event.requestId);
    last = Date.now();
  });
  wire.on("Network.loadingFailed", (event) => {
    waiting.delete(event.requestId);
    last = Date.now();
  });
  // Until every request has its answer and half a second has passed without another one.
  const quiet = async () => {
    const end = Date.now() + 60_000;
    while (waiting.size > 0 || Date.now() - last < 500) {
      if (Date.now() > end) throw new Error(`${page.name} still waits for ${[...waiting.values()].join(" ")}`);
      await new Promise((done) => setTimeout(done, 50));
    }
  };
  const visits = [];
  for (let visit = 0; visit < (again ? 2 : 1); visit += 1) {
    running = [];
    waiting.clear();
    const answer = await tab.goto(address + page.path, { waitUntil: "load" });
    if (answer.status() !== 200) throw new Error(`${page.path}: ${answer.status()}`);
    await tab
      .waitForFunction(
        (last) =>
          window.benchSeen.first > 0 &&
          (!last || window.benchSeen.complete > 0),
        page.last,
      )
      .catch(async (error) => {
        const state = await tab.evaluate(() => [
          window.benchSeen,
          document.querySelectorAll("time, relative-time").length,
        ]);
        throw new Error(
          `${page.name} was not drawn: ${JSON.stringify([page, state])} ${error}`,
        );
      });
    await quiet();
    const seen = await tab.evaluate(() => window.benchSeen);
    const sent = running.filter((r) => !r.kept);
    visits.push({
      first: seen.first,
      complete: page.last ? seen.complete : null,
      largest: seen.largest ?? null,
      requests: sent.length,
      bytes: sent.reduce((sum, r) => sum + r.bytes, 0),
      all: running,
    });
  }
  await context.close();
  return visits;
}

const browser = await chromium.launch({
  executablePath: process.env.CHROME && existsSync(process.env.CHROME) ? process.env.CHROME : undefined,
  args: ["--no-first-run", "--disable-extensions"],
});
const out = { version: browser.version(), pages: {} };
try {
  // The browser itself is warm before the first page.
  const first = await browser.newPage();
  await first.goto(`${address}/api/v1/version`);
  await first.close();
  for (const page of pages) {
    if (mode === "requests") {
      const asked = (visit) =>
        visit.all
          .filter((r) => r.method === "GET" && r.url.startsWith(address) && !STATIC.test(r.type))
          .map((r) => [r.status, r.url.slice(address.length)]);
      const [cold] = await open(browser, page, true);
      const [visit] = await open(browser, page, false);
      out.pages[page.name] = { cold: asked(cold), warm: asked(visit) };
    } else {
      const visits = await open(browser, page, mode === "time");
      for (const visit of visits) delete visit.all;
      out.pages[page.name] = visits;
    }
  }
} finally {
  await browser.close();
}
console.log(JSON.stringify(out));
