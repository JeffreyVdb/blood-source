// What somebody typed, chose or asked for last is what counts: no slow, old or missing answer may take
// it away. The answers are held back or left out on their way to the browser.
import assert from "node:assert/strict";
import { after, before, describe, it } from "node:test";
import { launch, openTab, visit } from "./browser.mjs";

const { address, people } = JSON.parse(process.env.EXAMPLE);
const API = "/api/blood-source/v1";

let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

function inPage(name, who, run) {
  it(name, { timeout: 60_000 }, async () => {
    const page = await openTab(browser, {
      address,
      cookie: people[who]?.cookie,
    });
    try {
      await run(page);
      assert.deepEqual(page.problems, []);
    } finally {
      await page.context().close();
    }
  });
}

/** Holds back all answers to `address` until `go`. `asked` is done when the first question is there. */
async function hold(page, address) {
  let go;
  let come;
  const gone = new Promise((resolve) => (go = resolve));
  const asked = new Promise((resolve) => (come = resolve));
  await page.route(address, async (route) => {
    come();
    await gone;
    await route.continue().catch(() => {});
  });
  return { go, asked };
}

const field = (page, name) => page.getByLabel(name, { exact: true });
const button = (page, name) => page.getByRole("button", { name, exact: true });
const says = (page, words) => page.getByText(words).first().waitFor();

describe("another tab signs in as somebody else", { concurrency: 4 }, () => {
  const become = (page, who) => {
    const [name, value] = people[who].cookie.split("=");
    return page
      .context()
      .addCookies([{ name, value, url: address }])
      .then(() =>
        page.evaluate(() => void window.dispatchEvent(new Event("focus"))),
      );
  };

  inPage("and this one shows the truth", "dot", async (page) => {
    await visit(page, "/dot/valves");
    await button(page, "Account: dot").waitFor();
    await become(page, "noura");
    await button(page, "Account: noura").waitFor();
    // A private repository of the other one.
    await says(page, "Nothing here");
  });

  inPage("and a form is not sent for them", "dot", async (page) => {
    await visit(page, "/user/settings");
    await field(page, "Place").fill("Elsewhere");
    await become(page, "noura");
    await says(page, "This browser is now signed in as another account.");
    assert.equal(await field(page, "Place").inputValue(), "Elsewhere");
    await button(page, "Save").click();
    await page
      .locator("form")
      .getByText("This browser is now signed in as another account.")
      .waitFor();
    const theirs = await page.request.get("/api/v1/users/noura");
    assert.notEqual((await theirs.json()).location, "Elsewhere");
    page.on("dialog", (dialog) => dialog.accept());
    await button(page, "Try again").click();
    await button(page, "Account: noura").waitFor();
    assert.notEqual(await field(page, "Place").inputValue(), "Elsewhere");
  });
});

describe("switching branches", { concurrency: 4 }, () => {
  const FILE = "/ada/showcase/src/branch/main/src/circuit.blood";
  const list = `**${API}/repos/ada/showcase/refs?*`;

  inPage("does not lead away from a newer page", undefined, async (page) => {
    await visit(page, "/ada/showcase");
    await visit(page, "/ada/showcase/commits/branch/main");
    await page.getByRole("link", { name: "Files" }).first().click();
    await page.waitForURL("**/ada/showcase");
    await page.locator(".tree a", { hasText: "src" }).first().click();
    await page.locator(".tree a", { hasText: "circuit.blood" }).click();
    await page.waitForURL(`**${FILE}`);
    await page.getByRole("tree").waitFor();
    const held = await hold(page, `**${API}/page/**/feature/x/y/**`);
    await page.keyboard.press("w");
    await page.getByRole("option", { name: "feature/x/y" }).click();
    await held.asked;
    await page.goBack();
    await page.locator(".tree a", { hasText: "circuit.blood" }).waitFor();
    held.go();
    await page._waitQuiet();
    assert.equal(
      new URL(page.url()).pathname,
      "/ada/showcase/src/branch/main/src",
    );
  });

  inPage("goes to what was typed last", undefined, async (page) => {
    await visit(page, FILE);
    await page.keyboard.press("w");
    await page.getByRole("option", { name: "feature/x/y" }).waitFor();
    // All of it before the next answer, as somebody types who knows the name.
    await page.getByRole("combobox").fill("v1.0.0");
    await page.keyboard.press("Enter");
    await page.waitForURL("**/src/tag/v1.0.0/src/circuit.blood");
  });

  inPage("says when the search failed", undefined, async (page) => {
    await visit(page, FILE);
    await page.route(list, (route) => route.abort());
    await page.keyboard.press("w");
    const dialog = page.getByRole("dialog");
    await dialog.getByText("The server is not responding.").waitFor();
    await page.unroute(list);
    await dialog.getByRole("button", { name: "Try again" }).click();
    await page.getByRole("option", { name: "feature/x/y" }).waitFor();
    page.problems = page.problems.filter((p) => !/ERR_FAILED/.test(p));
  });

  inPage("the palette waits for its answer too", "ada", async (page) => {
    await visit(page, "/ada/showcase");
    await page.keyboard.press("Control+k");
    await page.locator(".picker-choice[href='/ada/showcase']").last().waitFor();
    await page.getByRole("combobox").fill("ada/alb");
    await page.keyboard.press("Enter");
    await page.waitForURL("**/ada/album");
  });
});

describe("what comes after its page", { concurrency: 4 }, () => {
  /** The page without `part`, as when the server needs longer, until `now.is` says otherwise. */
  const without = async (page, path, part) => {
    const now = { missing: true };
    await page.route(
      (url) => url.pathname === `${API}/page${path}`,
      async (route) => {
        if (!now.missing) return route.continue();
        const response = await route.fetch();
        const body = { ...(await response.json()), [part]: null };
        const headers = { ...response.headers() };
        for (const name of ["etag", "content-encoding", "content-length"])
          delete headers[name];
        await route.fulfill({ status: 200, headers, json: body });
      },
    );
    return now;
  };
  /** The question that a page asks when something is missing. */
  const patient = (path) => (url) =>
    url.pathname === `${API}/page${path}` && url.search === "?patient=1";
  const allowed = (page) =>
    (page.problems = page.problems.filter((p) => !/ERR_FAILED/.test(p)));

  inPage("blame says when it failed", undefined, async (page) => {
    const path = "/ada/showcase/blame/branch/main/src/circuit.blood";
    const now = await without(page, path, "blame");
    const later = patient(path);
    await page.route(later, (route) => route.abort());
    await visit(page, path);
    const head = page.locator(".blame-head");
    await head.getByText("The server is not responding.").waitFor();
    assert.equal(await head.getByText("Looking through").count(), 0);
    now.missing = false;
    await page.unroute(later);
    await head.getByRole("button", { name: "Try again" }).click();
    await page.locator(".piece").first().waitFor();
    await head.getByRole("button").waitFor({ state: "detached" });
    allowed(page);
  });

  inPage(
    "a comparison says when there was too little time",
    undefined,
    async (page) => {
      const path = "/ada/engine/compare/v0.1.0...main";
      const now = await without(page, path, "diff");
      await visit(page, path);
      await says(page, "This took too long.");
      now.missing = false;
      await button(page, "Try again").click();
      await page.locator(".diff-file, .file-diff").first().waitFor();
    },
  );

  inPage("the last commit of a file", undefined, async (page) => {
    const path = "/ada/showcase/src/branch/main/src/circuit.blood";
    const now = await without(page, path, "last");
    const later = patient(path);
    await page.route(later, (route) => route.abort());
    await visit(page, path);
    const line = page.locator(".last-commit-later");
    await line.getByText("The server is not responding.").waitFor();
    now.missing = false;
    await page.unroute(later);
    await line.getByRole("button", { name: "Try again" }).click();
    await page.locator(".last-commit").waitFor();
    allowed(page);
  });
});

describe("small things", { concurrency: 4 }, () => {
  inPage("the start page shows a change at once", "dora", async (page) => {
    await visit(page, "/");
    const row = page.locator("main li", { hasText: "valves" }).first();
    await row.waitFor();
    await page.goto("/dot/valves/settings");
    await field(page, "Description").waitFor();
    // Into memory, and a moment later it would not be asked for again.
    await page.locator("a.wordmark").click();
    await row.waitFor();
    await page.goBack();
    await field(page, "Description").fill("Sorted by colour");
    const held = await hold(page, `**${API}/page/`);
    const about = page.getByRole("region", { name: "About this repository", exact: true });
    await button(about, "Save").click();
    await says(page, "The settings are saved.");
    await page.locator("a.wordmark").click();
    await held.asked;
    assert.equal(await page.getByText("All valves, by size").count(), 0);
    held.go();
    await says(page, "Sorted by colour");
  });

  inPage("the tree of files always has its active line", null, async (page) => {
    await visit(page, "/ada/showcase/src/branch/main/src/circuit.blood");
    const tree = page.getByRole("tree");
    await tree.locator("[aria-current=page]").waitFor();
    const active = () =>
      tree.evaluate((element) => {
        const id = element.getAttribute("aria-activedescendant");
        return document.getElementById(id)?.title;
      });
    assert.equal(await active(), "circuit.blood");
    // Many lines, so that it can be scrolled away.
    await tree.locator(".files-row[title=tests]").click();
    await page.keyboard.press("Home");
    const first = await active();
    assert.ok(first);
    await tree.evaluate((element) => (element.scrollTop = 1e6));
    await page.waitForFunction(
      () => document.querySelector("[role=tree]").scrollTop > 2000,
    );
    await page.waitForTimeout(100);
    assert.equal(await active(), first);
    await page.keyboard.press("ArrowDown");
    assert.ok(await active());
  });

  for (const [what, who, path, name] of [
    ["a new repository", "dora", "/repo/create", "Name"],
    ["a new organisation", "dora", "/org/create", "Name"],
    ["an organisation", "dot", "/org/dot-works/settings", undefined],
  ])
    inPage(`a description that is too long, of ${what}`, who, async (page) => {
      await visit(page, path);
      if (name) await field(page, name).fill("too-long");
      await field(page, "Description").fill("x".repeat(5000));
      await page.locator("main form [type=submit]").first().click();
      await page.locator("#description-note .error").waitFor();
      assert.equal(await page.locator(".notice.fail").count(), 0);
      assert.equal(
        await page.evaluate(() => document.activeElement?.id),
        "description",
      );
    });
});
