// The installed Chrome, opened on an example server. Nothing is downloaded.
import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";

// The packages belong to web/, which pins them.
const require = createRequire(
  new URL("../../web/package.json", import.meta.url),
);
const { chromium } = require("playwright-core");
export const axePath = require.resolve("axe-core/axe.min.js");
export const axeSource = readFileSync(axePath, "utf8");

const PLACES = [
  "google-chrome",
  "google-chrome-stable",
  "chromium",
  "chromium-browser",
];

const TIMEOUT = 45_000;

/** The browser to use: CHROME if it is set, else the first that is installed. */
export function findChrome() {
  const places = [
    process.env.CHROME,
    ...PLACES.map((name) => `/usr/bin/${name}`),
  ];
  return places.find((place) => place && existsSync(place));
}

export const launch = () =>
  chromium.launch({
    executablePath: findChrome(),
    args: ["--no-first-run", "--disable-extensions"],
  });

export const DESKTOP = { width: 1440, height: 900 };
export const PHONE = { width: 390, height: 844 };

async function makeContext(
  browser,
  { address, cookie, size = DESKTOP, touch = false },
) {
  const context = await browser.newContext({
    baseURL: address,
    viewport: size,
    hasTouch: touch,
    isMobile: touch,
    reducedMotion: "reduce",
    locale: "en-GB",
    timezoneId: "Europe/Brussels",
  });
  if (cookie) {
    const [name, value] = cookie.split("=");
    await context.addCookies([{ name, value, url: address }]);
  }
  await context.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (event) => {
      console.error(
        `Content policy: ${event.violatedDirective} stopped ${event.blockedURI}`,
      );
    });
  });
  return context;
}

function preparePage(page) {
  page.setDefaultTimeout(TIMEOUT);
  page.problems = [];
  page.on("console", (message) => {
    if (!["error", "warning"].includes(message.type())) return;
    // Chrome writes a line for each answer that is not 200. Those are answers like any other.
    if (
      /^Failed to load resource: the server responded with a status of 4\d\d/.test(
        message.text(),
      )
    )
      return;
    page.problems.push(`${message.type()}: ${message.text()}`);
  });
  page.on("pageerror", (error) =>
    page.problems.push(`exception: ${error.stack || `${error.name} ${error.message}`}`),
  );
  let requests = 0;
  const pending = new Set();
  const waiters = new Set();
  const wake = () => {
    if (pending.size === 0) {
      for (const resolve of waiters) resolve();
      waiters.clear();
    }
  };
  page.on("request", (request) => {
    requests += 1;
    pending.add(request);
  });
  page.on("requestfinished", (request) => {
    pending.delete(request);
    wake();
  });
  page.on("requestfailed", (request) => {
    pending.delete(request);
    wake();
  });
  page.on("close", () => {
    pending.clear();
    wake();
  });
  page._resetQuiet = () => pending.clear();
  page._waitQuiet = async () => {
    const deadline = performance.now() + TIMEOUT;
    while (!page.isClosed()) {
      if (pending.size > 0) {
        const left = Math.max(1, deadline - performance.now());
        await new Promise((resolve) => {
          const timer = setTimeout(() => {
            waiters.delete(done);
            resolve();
          }, left);
          const done = () => {
            clearTimeout(timer);
            resolve();
          };
          waiters.add(done);
        });
      }
      if (page.isClosed()) break;
      if (performance.now() >= deadline) {
        const left = [...pending].map(
          (r) => `${r.method()} ${new URL(r.url()).pathname}`,
        );
        throw new Error(`The page is still busy. Pending requests: ${left}`);
      }
      const seen = requests;
      await page.evaluate(
        () =>
          new Promise((resolve) =>
            requestAnimationFrame(() => requestAnimationFrame(resolve)),
          ),
      );
      if (pending.size === 0 && requests === seen) break;
    }
  };
  return page;
}

/**
 * A page of its own, signed in as `cookie` if there is one. `page.problems` collects what must
 * not happen: errors in the console, exceptions, and what the content policy has stopped.
 */
export async function openTab(browser, options) {
  const context = await makeContext(browser, options);
  return preparePage(await context.newPage());
}

/**
 * Shares one browser context per (cookie, touch) across read-only checks so immutable JS, CSS and
 * fonts stay in Chrome's cache while every check still runs in a fresh page of its own.
 */
export function contextPool(browser, { address, setup } = {}) {
  const contexts = new Map();
  const get = (cookie, touch) => {
    const key = `${cookie ?? ""}|${touch}`;
    let entry = contexts.get(key);
    if (!entry) {
      entry = (async () => {
        const context = await makeContext(browser, { address, cookie, touch });
        if (setup) await setup(context);
        return context;
      })();
      contexts.set(key, entry);
    }
    return entry;
  };
  return {
    async open({ cookie, size = DESKTOP, touch = false } = {}) {
      const context = await get(cookie, touch);
      const page = await context.newPage();
      if (size.width !== DESKTOP.width || size.height !== DESKTOP.height)
        await page.setViewportSize(size);
      return preparePage(page);
    },
    async close() {
      const all = [...contexts.values()];
      contexts.clear();
      await Promise.all(all.map(async (entry) => (await entry).close()));
    },
  };
}

/** Opens an address and waits until the page of the interface is there. */
export async function visit(page, path) {
  page._resetQuiet?.();
  const response = await page.goto(path);
  // The first is that of the page. A README can bring more.
  await page.locator("main h1").first().waitFor({ state: "attached" });
  await page.evaluate(() => document.fonts.ready);
  await (page._waitQuiet
    ? page._waitQuiet()
    : page.waitForLoadState("networkidle"));
  return response;
}

/** Wait for the debounced write before reloading or switching accounts. */
export async function savedDraft(page, text) {
  await page.waitForFunction(
    (wanted) =>
      Object.keys(localStorage).some(
        (key) =>
          key.startsWith("blood-source.draft:") &&
          localStorage.getItem(key).includes(wanted),
      ),
    text,
  );
}
