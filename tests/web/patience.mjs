// Pages whose answer lacks something at first, in a real browser. The server is that of patience.py: it
// keeps nothing in memory, and its Git is slow while the file `slow` is there.
import assert from "node:assert/strict";
import { rm, writeFile } from "node:fs/promises";
import { after, before, beforeEach, describe, it } from "node:test";
import { launch, openTab, visit } from "./browser.mjs";

const { address, people, slow } = JSON.parse(process.env.EXAMPLE);
const PAGE = "/api/blood-source/v1/page";

let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

/** A test with a page of its own, and the questions about pages that it asks. */
function inPage(name, run) {
  it(name, { timeout: 60_000 }, async () => {
    const page = await openTab(browser, {
      address,
      cookie: people.ada.cookie,
    });
    const asked = [];
    page.on("request", (request) => {
      const path = request.url().replace(address, "");
      if (path.startsWith(PAGE)) asked.push(path.slice(PAGE.length));
    });
    try {
      await run(page, asked);
      assert.deepEqual(page.problems, []);
    } finally {
      await page.context().close();
    }
  });
}

/** Each address was asked for once as it is, and once with patience. */
function askedTwice(asked, path) {
  const more = path.includes("?") ? "&" : "?";
  assert.deepEqual(
    asked.filter((one) => one.startsWith(path)),
    [path, `${path}${more}patient=1`],
  );
}

describe("while Git is slow", () => {
  beforeEach(() => writeFile(slow, ""));
  after(() => rm(slow, { force: true }));

  inPage("a directory gets its last commits", async (page, asked) => {
    await visit(page, "/ada/lines");
    await page.getByText("263 commits").waitFor();
    await page.locator("main").getByText("Merge the other").first().waitFor();
    askedTwice(asked, "/ada/lines");
  });

  inPage("blame gets its commits", async (page, asked) => {
    const path = "/ada/lines/blame/branch/main/dir/a.txt";
    // `visit` waits until nothing is asked any more, and then this is over.
    await page.goto(address + path, { waitUntil: "commit" });
    await page.getByText("Looking through the history").waitFor();
    await page.locator(".piece", { hasText: "One 129" }).waitFor();
    askedTwice(asked, path);
  });

  inPage("a comparison gets its diff", async (page, asked) => {
    const path = "/ada/lines/compare/other...main";
    // `visit` waits until nothing is asked any more, and then this is over.
    await page.goto(address + path, { waitUntil: "commit" });
    // All that is known is there meanwhile.
    await page.getByText("Finding what changed takes a while.").waitFor();
    await page.locator(".compare-commits").waitFor();
    await page.getByRole("region", { name: "Changes" }).waitFor();
    await page.locator("main").getByText("a.txt").first().waitFor();
    askedTwice(asked, path);
  });

  inPage("a graph is whole down to its first commit", async (page, asked) => {
    await visit(page, "/ada/lines/graph");
    await page.waitForFunction(() => {
      window.scrollTo(0, document.body.scrollHeight);
      return document
        .querySelector("main")
        .textContent.includes("These are all 263 commits.");
    });
    const later = asked.filter((one) => one.includes("skip="));
    assert.equal(later.length, 2);
    for (const one of later) assert.match(one, /&order=graph&patient=1$/);
  });
});

describe("deleted branches", () => {
  inPage("have pages of their own, and are found by name", async (page) => {
    await visit(page, "/ada/lines/branches");
    const deleted = page.locator(".deleted li");
    const pages = page.getByRole("navigation", {
      name: "Pages of deleted branches",
    });
    assert.equal(await deleted.count(), 20);
    await pages.getByRole("link", { name: "Next" }).click();
    await page.waitForURL(/\?deleted=2#deleted-branches$/);
    await pages.getByRole("link", { name: "Next" }).click();
    await page.waitForURL(/\?deleted=3#deleted-branches$/);
    await page.waitForFunction(
      () => document.querySelectorAll(".deleted li").length === 5,
    );
    assert.equal(await pages.getByRole("link", { name: "Next" }).count(), 0);
    await page.getByRole("searchbox").fill("old/11");
    await page.waitForFunction(
      () => document.querySelectorAll(".deleted li").length === 1,
    );
    await page.getByRole("button", { name: "Bring back old/11" }).click();
    await page.locator(".ref-list .ref-link", { hasText: "old/11" }).waitFor();
    await deleted.waitFor({ state: "detached" });
  });
});
