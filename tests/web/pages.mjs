// The interface in a real browser, on the example server that run.py has started.
import assert from "node:assert/strict";
import { after, before, describe, it } from "node:test";
import {
  axeSource,
  contextPool,
  DESKTOP,
  launch,
  openTab,
  PHONE,
  visit,
} from "./browser.mjs";

const { address, people } = JSON.parse(process.env.EXAMPLE);
const API = "/api/blood-source/v1";
const NARROW = { width: 320, height: 640 };

let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

/** A test with a page of its own. Whatever it does, the browser may have nothing to complain. */
function inPage(name, options, run) {
  it(name, { timeout: 60_000 }, async () => {
    const { who, ...rest } = options;
    const page = await openTab(browser, {
      address,
      cookie: people[who]?.cookie,
      ...rest,
    });
    try {
      await run(page);
      assert.deepEqual(page.problems, []);
    } finally {
      await page.context().close();
    }
  });
}

/** Which questions the page asks, without the address of the server. */
function listen(page, part = API) {
  const asked = [];
  page.on("request", (request) => {
    const path = decodeURI(request.url().replace(address, ""));
    if (path.includes(part)) asked.push(path);
  });
  return asked;
}

const focused = (page) =>
  page.evaluate(() => document.activeElement?.textContent?.trim());
const heading = (page) => page.locator("main h1").first();
const path = (page) =>
  page.evaluate(() => decodeURI(location.pathname + location.hash));

async function checkAxe(page) {
  // The policy of the page allows no script of ours. This one comes in by the browser's own way.
  await page.evaluate(axeSource);
  const found = await page.evaluate(() =>
    window.axe.run(document, { resultTypes: ["violations"] }),
  );
  const words = found.violations.map(
    (v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" | ")}`,
  );
  assert.deepEqual(words, []);
}

const EVERYWHERE = [
  ["ada", "/"],
  ["ada", "/ada/engine"],
  [undefined, "/ada/engine"],
  ["ada", "/ada/engine/src/branch/main/src"],
  ["ada", "/ada/engine/src/branch/feature/plasma/src/plasma"],
  ["ada", "/ada/engine/src/branch/main/src/valve/valve.blood#L25-L31"],
  [
    "ada",
    "/ada/engine/src/branch/main/docs/a%20file%20with%20blanks%20%26%20signs%20%231.md",
  ],
  ["ada", "/ada/workbench"],
  [undefined, "/ada/workbench"],
  ["ada", "/ada/engine/branches"],
  [undefined, "/ada/notes"],
  [undefined, "/user/login"],
];

describe("pages", { concurrency: 6 }, () => {
  let pool;
  before(() => (pool = contextPool(browser, { address })));
  after(() => pool.close());
  for (const [who, target] of EVERYWHERE) {
    for (const [name, size] of [
      ["desktop", DESKTOP],
      ["phone", PHONE],
      ["a narrow phone", NARROW],
    ]) {
      it(
        `${target} for ${who ?? "nobody"} on ${name}`,
        { timeout: 60_000 },
        async () => {
          const page = await pool.open({
            cookie: people[who]?.cookie,
            size,
            touch: size !== DESKTOP,
          });
          try {
            await visit(page, target);
            const [inner, wide] = await page.evaluate(() => [
              innerWidth,
              document.documentElement.scrollWidth,
            ]);
            assert.ok(
              wide <= inner,
              `${wide} pixels wide in a window of ${inner}`,
            );
            await checkAxe(page);
            assert.deepEqual(page.problems, []);
          } finally {
            await page.close();
          }
        },
      );
    }
  }
});

describe("fast", { concurrency: 4 }, () => {
  inPage(
    "uses what the server told the browser to fetch, and asks for nothing twice",
    { who: "ada" },
    async (page) => {
      const asked = listen(page);
      await visit(page, "/ada/engine/src/branch/main/src");
      // Chrome complains about something fetched in vain only after some seconds.
      await page.waitForTimeout(4000);
      assert.deepEqual(asked.sort(), [
        // Who of the people on it has a picture: once, after the page is there.
        `${API}/avatars?names=ada,cleo`,
        `${API}/page/ada/engine/src/branch/main/src`,
        `${API}/session`,
      ]);
    },
  );

  inPage("the same for somebody who is not signed in", {}, async (page) => {
    const asked = listen(page);
    await visit(page, "/ada/engine");
    await page.waitForTimeout(4000);
    assert.deepEqual(asked.sort(), [
      `${API}/avatars?names=bo`,
      `${API}/page/ada/engine`,
      `${API}/session`,
    ]);
  });

  inPage(
    "fetches a page when the pointer rests on its link, and shows it without another question",
    {},
    async (page) => {
      await visit(page, "/ada/engine");
      const asked = listen(page, `${API}/page`);
      const link = page.getByRole("link", { name: "docs", exact: true });
      await Promise.all([
        page.waitForResponse((r) => r.url().endsWith("/branch/main/docs")),
        link.hover(),
      ]);
      await page.waitForLoadState("networkidle");
      await link.click();
      await page.getByRole("link", { name: "pressure.md" }).waitFor();
      assert.deepEqual(asked, [`${API}/page/ada/engine/src/branch/main/docs`]);
    },
  );

  inPage(
    "shows a page from before at once, and asks again in the background",
    {},
    async (page) => {
      await visit(page, "/ada/engine");
      await page.getByRole("link", { name: "docs", exact: true }).click();
      await page.getByRole("link", { name: "pressure.md" }).waitFor();
      // Longer than an answer counts as fresh.
      await page.waitForTimeout(3200);
      let release;
      const held = new Promise((resolve) => (release = resolve));
      await page.route(`**${API}/page/ada/engine`, async (route) => {
        await held;
        await route.continue();
      });
      await page.goBack();
      await page
        .getByRole("link", { name: "Makefile", exact: true })
        .waitFor({ timeout: 1000 });
      const again = page.waitForResponse((r) =>
        r.url().endsWith("/page/ada/engine"),
      );
      release();
      // The browser has kept it, so the server only confirms it.
      assert.equal((await again).status(), 200);
    },
  );

  inPage(
    "keeps the old page while the new one loads, then shows its shape",
    {},
    async (page) => {
      await visit(page, "/ada/engine");
      let release;
      const held = new Promise((resolve) => (release = resolve));
      await page.route("**/page/ada/engine/branches", async (route) => {
        await held;
        await route.continue();
      });
      await page.getByRole("link", { name: /^Branches/ }).click();
      // The line that says so, above the old page. Both at once, however slow this machine is.
      await page.waitForFunction(
        () =>
          document.querySelector(".progress.on") &&
          document.querySelector("main a[href$='/Makefile']"),
        undefined,
        { polling: "raf" },
      );
      await page.locator(".shape").waitFor();
      assert.ok(
        await page
          .getByRole("link", { name: "engine", exact: true })
          .isVisible(),
      );
      release();
      await page.locator(".ref-list").first().waitFor();
      assert.equal(await page.locator(".shape").count(), 0);
      assert.equal(await focused(page), "Branches");
      assert.equal(await page.locator(".progress.on").count(), 0);
    },
  );

  inPage(
    "goes back to where one was",
    { size: { width: 1000, height: 300 } },
    async (page) => {
      await visit(page, "/ada/engine");
      await page
        .getByRole("link", { name: "Makefile", exact: true })
        .scrollIntoViewIfNeeded();
      const y = await page.evaluate(() => scrollY);
      assert.ok(y > 50, `scrolled to ${y}`);
      await page.getByRole("link", { name: "Makefile", exact: true }).click();
      await page.locator(".lines").waitFor();
      assert.equal(await page.evaluate(() => scrollY), 0);
      await page.goBack();
      await page.getByRole("link", { name: "LICENSE", exact: true }).waitFor();
      await page.waitForFunction((y) => Math.abs(scrollY - y) < 2, y);
    },
  );
});

describe("answers", { concurrency: 4 }, () => {
  inPage(
    "says the same about what is hidden and what does not exist",
    { who: "bo" },
    async (page) => {
      const hidden = await visit(page, "/ada/notes");
      const words = await page.locator("main").textContent();
      const missing = await visit(page, "/ada/nones");
      assert.equal(hidden.status(), 404);
      assert.equal(missing.status(), 404);
      assert.equal(
        words.replace("/ada/notes", "/ada/nones"),
        await page.locator("main").textContent(),
      );
    },
  );

  inPage(
    "keeps the head of the repository around what does not exist in it",
    {},
    async (page) => {
      await visit(page, "/ada/engine/src/branch/main/nothing");
      await page.getByRole("link", { name: "Commits" }).waitFor();
      assert.equal(await heading(page).textContent(), "Nothing here");
    },
  );

  inPage(
    "says that the server does not respond, and recovers",
    {},
    async (page) => {
      await visit(page, "/ada/engine");
      await page.context().setOffline(true);
      await page.getByRole("link", { name: /^Tags/ }).click();
      await page.getByText("The server is not responding.").waitFor();
      await page.context().setOffline(false);
      await page.getByRole("heading", { name: "Tags" }).waitFor();
      // Its styles are fetched again too.
      await page.waitForFunction(
        () =>
          getComputedStyle(document.querySelector(".list-tools")).display ===
          "flex",
      );
      page.problems = page.problems.filter(
        (p) =>
          !/INTERNET_DISCONNECTED|dynamically imported|preload CSS/.test(p),
      );
    },
  );

  inPage(
    "follows a repository to its new name",
    { who: "cleo" },
    async (page) => {
      const ask = await page.request.patch(`/api/v1/repos/bo/field-guide`, {
        headers: { Authorization: `token ${people.bo.token}` },
        data: { name: "valve-guide" },
      });
      assert.equal(ask.status(), 200, await ask.text());
      await visit(page, "/bo/field-guide/src/branch/main/valves");
      await page.waitForURL("**/bo/valve-guide/src/branch/main/valves");
      await page.getByRole("link", { name: "ball.md" }).waitFor();
      await page
        .getByRole("link", { name: "valve-guide", exact: true })
        .first()
        .waitFor();
    },
  );
});

describe("keyboard", { concurrency: 4 }, () => {
  inPage(
    "goes to a repository through the palette",
    { who: "ada" },
    async (page) => {
      await visit(page, "/");
      await page.keyboard.press("Control+k");
      await page.getByRole("combobox").waitFor();
      await page.keyboard.type("donor");
      await page.getByRole("option", { name: "blood-bank/donors" }).waitFor();
      await checkAxe(page);
      await page.keyboard.press("Enter");
      await page.waitForURL("**/blood-bank/donors");
      await page.getByRole("link", { name: "TODO", exact: true }).waitFor();
      assert.equal(await focused(page), "blood-bank/donors");
      assert.equal(await page.title(), "blood-bank/donors: Blood Source");
    },
  );

  inPage("goes to a file by some of its letters", {}, async (page) => {
    await visit(page, "/ada/engine/src/branch/feature/plasma");
    await page.keyboard.press("t");
    await page.getByRole("combobox").waitFor();
    await page.keyboard.type("plaplablo");
    await page.getByRole("option").first().waitFor();
    // The name stands before the directory.
    assert.equal(
      (await page.locator(".hit").allTextContents()).join(""),
      "plablopla",
    );
    await checkAxe(page);
    await page.keyboard.press("Enter");
    await page.waitForURL("**/feature/plasma/src/plasma/plasma.blood");
    await page.locator(".lines").waitFor();
  });

  inPage("finds one of 60,000 files as fast as one types", {}, async (page) => {
    await visit(page, "/ada/atlas");
    await page.keyboard.press("t");
    await page.getByRole("option").first().waitFor();
    await page.keyboard.type("buffer59000");
    await page.locator(".picker-choice", { hasText: "59000.c" }).waitFor();
    const slowest = await page.evaluate(async () => {
      const field = document.querySelector("[role=combobox]");
      let most = 0;
      for (const text of [
        "d",
        "dr",
        "drv",
        "drvd",
        "drvde",
        "drvdev",
        "drvdev1",
        "zzz",
        "e",
      ]) {
        const begin = performance.now();
        field.value = text;
        field.dispatchEvent(new InputEvent("input", { bubbles: true }));
        await new Promise((resolve) =>
          requestAnimationFrame(() => setTimeout(resolve)),
        );
        most = Math.max(most, performance.now() - begin);
      }
      return most;
    });
    console.log(
      `    The slowest letter took ${slowest.toFixed(0)} ms until it was drawn.`,
    );
    // Generous, for busy machines. docs/PERFORMANCE.md has what is usual.
    assert.ok(slowest < 500, `${slowest} ms`);
  });

  inPage(
    "switches to another branch and stays at the path",
    {},
    async (page) => {
      await visit(page, "/ada/engine/src/branch/main/src/valve");
      await page.keyboard.press("w");
      await page.getByRole("combobox").waitFor();
      await page.keyboard.type("plas");
      await page.getByRole("option", { name: "feature/plasma" }).waitFor();
      await checkAxe(page);
      await page.keyboard.press("Enter");
      await page.waitForURL("**/src/branch/feature/plasma/src/valve");
    },
  );

  inPage(
    "has a sheet with all shortcuts, and gives the focus back",
    {},
    async (page) => {
      await visit(page, "/ada/engine");
      await page.getByRole("link", { name: "docs", exact: true }).focus();
      await page.keyboard.press("?");
      await page.getByRole("dialog", { name: "Keyboard shortcuts" }).waitFor();
      await page.getByText("Go to file").last().waitFor();
      await checkAxe(page);
      await page.keyboard.press("Escape");
      await page.getByRole("dialog").waitFor({ state: "detached" });
      assert.equal(await focused(page), "docs");
    },
  );

  inPage(
    "does nothing while somebody types, and nothing when it is turned off",
    {},
    async (page) => {
      await visit(page, "/user/login");
      await page.getByLabel("Account name").fill("");
      await page.keyboard.type("g?t");
      assert.equal(await page.getByLabel("Account name").inputValue(), "g?t");
      assert.equal(await page.getByRole("dialog").count(), 0);
      await visit(page, "/ada/engine");
      await page.keyboard.press("?");
      await page.getByLabel("Shortcuts with a single key").uncheck();
      await page.keyboard.press("Escape");
      await page.keyboard.press("t");
      await page.waitForTimeout(300);
      assert.equal(await page.getByRole("dialog").count(), 0);
      await page.keyboard.press("Control+k");
      await page.getByRole("dialog").waitFor();
    },
  );

  inPage(
    "goes to the parts of a repository with two keys",
    {},
    async (page) => {
      await visit(page, "/ada/engine");
      await page.keyboard.press("g");
      await page.keyboard.press("b");
      await page.waitForURL("**/ada/engine/branches");
      assert.equal(
        await page
          .getByRole("link", { name: /^Branches/ })
          .getAttribute("aria-current"),
        "page",
      );
    },
  );

  inPage(
    "opens the account menu, and closes it with Escape",
    { who: "ada" },
    async (page) => {
      await visit(page, "/ada/engine");
      const button = page.getByRole("button", { name: "Account: ada" });
      await button.focus();
      await page.keyboard.press("ArrowDown");
      await page.waitForFunction(
        () => document.activeElement?.textContent.trim() === "Your page",
      );
      await checkAxe(page);
      await page.keyboard.press("Escape");
      await page.waitForFunction(
        () =>
          document.activeElement?.getAttribute("aria-label") === "Account: ada",
      );
    },
  );
});

describe("code", { concurrency: 4 }, () => {
  const FILE = "/ada/engine/src/branch/main/src/valve/valve.blood";

  inPage("makes links to lines", {}, async (page) => {
    await visit(page, FILE);
    const numbers = page.locator(".numbers").first();
    await numbers.click({ position: { x: 10, y: 24 * 3 + 5 } });
    assert.equal(await path(page), `${FILE}#L4`);
    await numbers.click({
      position: { x: 10, y: 24 * 8 + 5 },
      modifiers: ["Shift"],
    });
    assert.equal(await path(page), `${FILE}#L4-L9`);
    await page.getByText("Lines 4 to 9").waitFor();
  });

  inPage(
    "goes to a line by keyboard",
    { size: { width: 1000, height: 400 } },
    async (page) => {
      await visit(page, FILE);
      await page.keyboard.press("l");
      await page.getByLabel("Line", { exact: true }).waitFor();
      await page.keyboard.type("30");
      await page.keyboard.press("Enter");
      await page.waitForURL(`**${FILE}#L30`);
      await page.waitForFunction(() => {
        const at = document
          .querySelector(".marked-lines")
          .getBoundingClientRect();
        return at.top > 0 && at.bottom < innerHeight;
      });
    },
  );

  inPage(
    "opens at the line of the address",
    { size: { width: 1000, height: 300 } },
    async (page) => {
      await visit(page, `${FILE}#L35`);
      await page.waitForFunction(() => {
        const at = document
          .querySelector(".marked-lines")
          .getBoundingClientRect();
        return at.top > 0 && at.bottom < innerHeight;
      });
    },
  );
});
