// Wikis in a real browser. example_wiki.py has what is in them. Tests that change something write pages of
// their own, because all run side by side, and the repositories of wim are each for one test.
import assert from "node:assert/strict";
import { after, before, describe, it } from "node:test";
import {
  axeSource,
  contextPool,
  DESKTOP,
  launch,
  openTab,
  PHONE,
  savedDraft,
  visit,
} from "./browser.mjs";

const { address, people } = JSON.parse(process.env.EXAMPLE);
const NARROW = { width: 360, height: 640 };
const WIKI = "/ada/engine/wiki";
const API = `/api/v1/repos${WIKI}`;

let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

function inPage(name, options, run) {
  it(name, { timeout: 60_000 }, async () => {
    const { who, ...rest } = options;
    const page = await openTab(browser, {
      address,
      cookie: people[who]?.cookie,
      ...rest,
    });
    page.on("dialog", (dialog) => {
      if (dialog.type() !== "beforeunload")
        page.problems.push(`dialog: ${dialog.message()}`);
      dialog.accept().catch(() => {});
    });
    try {
      await run(page);
      assert.deepEqual(page.problems, []);
    } finally {
      await page.context().close();
    }
  });
}

async function api(who, method, path, data) {
  const answer = await fetch(address + path, {
    method,
    body: data && JSON.stringify(data),
    headers: {
      Authorization: `token ${people[who].token}`,
      "Content-Type": "application/json",
    },
  });
  const text = await answer.text();
  assert.ok(answer.ok, `${method} ${path}: ${answer.status} ${text}`);
  return text && JSON.parse(text);
}
const encoded = (text) => Buffer.from(text).toString("base64");
const write = (who, title, text) =>
  api(who, "POST", `${API}/new`, { title, content_base64: encoded(text) });
const change = (who, link, text) =>
  api(who, "PATCH", `${API}/page/${link}`, { content_base64: encoded(text) });
const textOf = async (link) =>
  Buffer.from(
    (await api("ada", "GET", `${API}/page/${link}`)).content_base64,
    "base64",
  ).toString();

const button = (page, name) => page.getByRole("button", { name, exact: true });
const link = (page, name) => page.getByRole("link", { name, exact: true });
const heading = (page, name) =>
  page.getByRole("heading", { level: 1, name, exact: true });
const says = (page, words) => page.getByText(words).first().waitFor();
const field = (page) => page.getByRole("textbox", { name: "Text" });

const EVERYWHERE = [
  [undefined, WIKI],
  ["bo", WIKI],
  ["bo", `${WIKI}/_pages`],
  ["bo", `${WIKI}/Home?action=_revision`],
  ["bo", `${WIKI}/Home?action=_edit`],
  ["bo", `${WIKI}/_new`],
  ["bo", `${WIKI}/Nothing-here`],
  ["bo", `${WIKI}/images/circuit.png`],
  ["wim", "/wim/drafts/wiki"],
  ["wim", "/wim/rules/settings/wiki"],
  ["wim", "/wim/large/wiki/Everything"],
  ["wim", "/wim/large/wiki/Bytes"],
  ["wim", "/wim/large/wiki/Everything?action=_edit"],
];

describe("every page of a wiki", { concurrency: 6 }, () => {
  let pool;
  before(() => (pool = contextPool(browser, { address })));
  after(() => pool.close());
  for (const [who, path] of EVERYWHERE)
    it(`${path}, ${who ?? "a stranger"}`, { timeout: 60_000 }, async () => {
      for (const size of [DESKTOP, PHONE, NARROW]) {
        const page = await pool.open({ cookie: people[who]?.cookie, size });
        try {
          await visit(page, path);
          const wide = await page.evaluate(
            () => document.documentElement.scrollWidth - innerWidth,
          );
          assert.ok(wide <= 0, `${wide}px too wide at ${size.width}`);
          await page.evaluate(axeSource);
          const found = await page.evaluate(() =>
            window.axe.run(document, { resultTypes: ["violations"] }),
          );
          assert.deepEqual(
            found.violations.map(
              (v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" | ")}`,
            ),
            [],
          );
          assert.deepEqual(page.problems, []);
        } finally {
          await page.close();
        }
      }
    });
});

describe("reading", { concurrency: 4 }, () => {
  inPage(
    "links, a picture, and what stands beside a page",
    {},
    async (page) => {
      await visit(page, "/ada/engine");
      await link(page, "Wiki").click();
      await heading(page, "Home").waitFor();
      assert.equal(await button(page, "Edit").count(), 0);
      assert.equal(await link(page, "Edit").count(), 0);
      await says(page, "On call:");
      await says(page, "Something wrong?");
      await page.waitForFunction(
        () => document.querySelector(".wiki-text img")?.naturalWidth === 640,
      );
      await page.locator(".wiki-text").getByText("Bleed a valve").click();
      await heading(page, "Bleed a valve").waitFor();
      await says(page, "Open the valve a quarter turn.");
      // A picture is a file, and no page of the interface.
      await visit(page, `${WIKI}/images/circuit.png`);
      const file = link(page, "Open the file");
      assert.equal(await file.getAttribute("rel"), "external");
      const answer = await fetch(address + (await file.getAttribute("href")));
      assert.equal(answer.headers.get("content-type"), "image/png");
    },
  );

  inPage("titles that are HTML run nothing", { who: "ada" }, async (page) => {
    await visit(page, `${WIKI}/_pages`);
    await page.locator(".wiki-rows").getByText("<img src=x").click();
    await page
      .locator("h1")
      .getByText("<img src=x onerror=alert(1)>")
      .waitFor();
    await link(page, "History").click();
    await page.locator("h1").getByText("History of").waitFor();
  });

  inPage("an earlier version", { who: "bo" }, async (page) => {
    await visit(page, WIKI);
    await link(page, "History").click();
    await link(page, "Begin the wiki").click();
    await says(page, "This is an earlier version");
    await page.getByRole("heading", { name: "Welcome" }).waitFor();
    assert.equal(await link(page, "Edit").count(), 0);
    await link(page, "Read the current one").click();
    await says(page, "Where to begin");
  });

  inPage("a page that somebody deleted", { who: "bo" }, async (page) => {
    await visit(page, `${WIKI}/Thrown-away`);
    await says(page, "There is no page with this title.");
    await visit(page, `${WIKI}/Thrown-away?action=_revision`);
    await says(page, "The page is not there any more.");
    await link(page, "A page to be deleted").click();
    await says(page, "It was here.");
  });

  inPage("a wiki elsewhere", { who: "wim" }, async (page) => {
    await visit(page, "/wim/elsewhere");
    const tab = link(page, "Wiki");
    assert.equal(await tab.getAttribute("href"), "https://wiki.example/pump");
    assert.match(await tab.getAttribute("rel"), /noopener.*external/);
  });
});

describe("writing", { concurrency: 4 }, () => {
  inPage("the first page", { who: "wim" }, async (page) => {
    await visit(page, "/wim/drafts/wiki");
    await link(page, "Write the first page").click();
    assert.equal(await page.getByLabel("Title").inputValue(), "Home");
    await field(page).fill("# Drafts\n\nSee [[Second page]].");
    await button(page, "Preview").click();
    const to = await page
      .locator(".writing-look")
      .getByRole("link", { name: "Second page" })
      .getAttribute("href");
    assert.equal(to, "/wim/drafts/wiki/Second-page");
    await button(page, "Write").click();
    await button(page, "Save the page").click();
    await heading(page, "Home").waitFor();
    await link(page, "Second page").click();
    await link(page, "Write this page").click();
    assert.equal(await page.getByLabel("Title").inputValue(), "Second page");
  });

  inPage("a page, from its title to its end", { who: "bo" }, async (page) => {
    await visit(page, WIKI);
    await link(page, "New page").click();
    await button(page, "Save the page").click();
    await says(page, "Enter a title.");
    await page.getByLabel("Title").fill("Home");
    await field(page).fill("Grüße 🩸\nsecond line");
    await button(page, "Save the page").click();
    await says(page, "A page with this title already exists. Choose another title or edit that page.");
    await page.getByLabel("Title").fill("Seals: old & new?");
    await page.getByLabel("Summary of the change").fill("About seals");
    await button(page, "Save the page").click();
    await heading(page, "Seals: old & new?").waitFor();
    await says(page, "second line");

    await link(page, "Edit").click();
    assert.equal(await field(page).inputValue(), "Grüße 🩸\nsecond line");
    await page.getByLabel("Title").fill("Seals");
    await button(page, "Save the page").click();
    await heading(page, "Seals").waitFor();
    assert.equal(await textOf("Seals"), "Grüße 🩸\nsecond line");
    await link(page, "History").click();
    await link(page, "About seals").waitFor();
    await link(page, "Read the page").click();

    await button(page, "More about this page").click();
    await button(page, "Delete this page").click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Delete this page" })
      .click();
    await heading(page, "Home").waitFor();
    assert.equal(await link(page, "Seals").count(), 0);
  });

  inPage("two at once lose nothing", { who: "bo" }, async (page) => {
    await write("ada", "Shared", "one\n");
    await visit(page, `${WIKI}/Shared?action=_edit`);
    await field(page).fill("one\nmine\n");
    await savedDraft(page, "mine");
    await change("cleo", "Shared", "one\nhers\n");
    await button(page, "Save the page").click();
    await says(page, "What your text would change");
    assert.equal(await textOf("Shared"), "one\nhers\n");
    assert.equal(await field(page).inputValue(), "one\nmine\n");
    await field(page).fill("one\nhers\nmine\n");
    await page.locator(".writing-end button").click();
    await heading(page, "Shared").waitFor();
    assert.equal(await textOf("Shared"), "one\nhers\nmine\n");
  });

  inPage("a page that is deleted meanwhile", { who: "bo" }, async (page) => {
    await write("ada", "Short lived", "one\n");
    await visit(page, `${WIKI}/Short-lived?action=_edit`);
    await field(page).fill("kept\n");
    await api("ada", "DELETE", `${API}/page/Short-lived`);
    await button(page, "Save the page").click();
    await says(page, "Somebody deleted this page");
    await button(page, "Save as a new page").click();
    await heading(page, "Short lived").waitFor();
    assert.equal(await textOf("Short-lived"), "kept\n");
  });

  inPage("a draft stays in the browser", { who: "cleo" }, async (page) => {
    await write("ada", "Slow work", "one\n");
    await visit(page, `${WIKI}/Slow-work?action=_edit`);
    await field(page).fill("one\nhalf a thought");
    await savedDraft(page, "half a thought");
    await change("ada", "Slow-work", "two\n");
    await visit(page, `${WIKI}/Slow-work?action=_edit`);
    await page.waitForFunction(() =>
      document.querySelector("textarea")?.value.includes("half a thought"),
    );
    // It began with a text that is not there any more, and that is said before anything is saved.
    await button(page, "Save the page").click();
    await says(page, "What your text would change");
    assert.equal(await textOf("Slow-work"), "two\n");
  });
});

describe("the settings", () => {
  inPage(
    "off, on, elsewhere, deleted and back",
    { who: "wim" },
    async (page) => {
      const settings = "/wim/rules/settings/wiki";
      await visit(page, settings);
      const on = page.getByRole("checkbox", { name: /^Use the wiki/ });
      await on.uncheck();
      await button(page, "Save").click();
      await says(page, "The settings of the wiki are saved.");
      const tab = page
        .locator(".repo-head")
        .getByRole("link", { name: "Wiki" });
      await tab.waitFor({ state: "detached" });
      await visit(page, "/wim/rules/wiki");
      assert.equal(await heading(page, "Home").count(), 0);

      await visit(page, settings);
      await on.check();
      await page
        .getByLabel("Address of a wiki elsewhere")
        .fill("ftp://x.example");
      await button(page, "Save").click();
      await says(page, "The address must begin with https://");
      await page.getByLabel("Address of a wiki elsewhere").fill("");
      const branch = page.getByLabel("Branch");
      await branch.fill("nowhere");
      await button(page, "Save").click();
      await says(page, "There is no such branch.");
      // One mistake, and nothing of it is saved.
      const now = await api("wim", "GET", "/api/v1/repos/wim/rules");
      assert.equal(now.has_wiki, false);
      await branch.fill("main");
      await button(page, "Save").click();
      await tab.waitFor();

      await button(page, "Delete the wiki").click();
      await page
        .getByRole("dialog")
        .getByRole("button", { name: "Delete the wiki" })
        .click();
      await says(page, "Deleted wikis");
      await visit(page, "/wim/rules/wiki");
      await says(page, "A wiki without pages");
      await visit(page, settings);
      await button(page, "Restore").click();
      await page.getByText("Deleted wikis").waitFor({ state: "detached" });
      await visit(page, "/wim/rules/wiki");
      await says(page, "The rules.");
    },
  );
});
