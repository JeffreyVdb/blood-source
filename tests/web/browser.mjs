// The installed Chrome, opened on an example server. Nothing is downloaded.
import { existsSync } from "node:fs";
import { createRequire } from "node:module";

// The packages belong to web/, which pins them.
const require = createRequire(
  new URL("../../web/package.json", import.meta.url),
);
const { chromium } = require("playwright-core");
export const axePath = require.resolve("axe-core/axe.min.js");

const PLACES = [
  "google-chrome",
  "google-chrome-stable",
  "chromium",
  "chromium-browser",
];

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

/**
 * A page of its own, signed in as `cookie` if there is one. `page.problems` collects what must
 * not happen: errors in the console, exceptions, and what the content policy has stopped.
 */
export async function openTab(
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
  const page = await context.newPage();
  page.setDefaultTimeout(process.env.CI ? 25_000 : 8_000);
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
    page.problems.push(`exception: ${error.stack ?? error}`),
  );
  await page.addInitScript(() => {
    document.addEventListener("securitypolicyviolation", (event) => {
      console.error(
        `Content policy: ${event.violatedDirective} stopped ${event.blockedURI}`,
      );
    });
  });
  return page;
}

/** Opens an address and waits until the page of the interface is there. */
export async function visit(page, path) {
  const response = await page.goto(path);
  // The first is that of the page. A README can bring more.
  await page.locator("main h1").first().waitFor({ state: "attached" });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForLoadState("networkidle");
  return response;
}
