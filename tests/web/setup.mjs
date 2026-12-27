// The first administrator of a new server, on a server without accounts that run.py has started. The
// tests run in this order: the last ones create the account.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { after, before, describe, it } from "node:test";
import { axePath, DESKTOP, launch, openTab, PHONE, visit } from "./browser.mjs";

const { address, link } = JSON.parse(process.env.EXAMPLE);
const CODE = link.split("#")[1];
const PASSWORD = "correct horse battery";
const NARROW = { width: 320, height: 640 };

let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

function inPage(name, options, run) {
  it(name, { timeout: 60_000 }, async () => {
    const page = await openTab(browser, { address, ...options });
    page.asked = [];
    page.on("request", (request) => page.asked.push(request.url()));
    try {
      await run(page);
      assert.deepEqual(page.problems, []);
      for (const url of page.asked) assert.ok(!url.includes(CODE), url);
    } finally {
      await page.context().close();
    }
  });
}

const field = (page, name) => page.getByLabel(name, { exact: true });
const focused = (page) => page.evaluate(() => document.activeElement?.id);
const press = async (page, ...keys) => {
  for (const key of keys) await page.keyboard.press(key);
};

async function checkLooks(page) {
  assert.ok(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
    "wider than the window",
  );
  await page.evaluate(await readFile(axePath, "utf8"));
  const found = await page.evaluate(() =>
    window.axe.run(document, { resultTypes: ["violations"] }),
  );
  assert.deepEqual(
    found.violations.map((v) => `${v.id}: ${v.nodes[0].html}`),
    [],
  );
}

describe("a new server", { concurrency: 1 }, () => {
  for (const [what, size] of Object.entries({ DESKTOP, PHONE, NARROW }))
    inPage(`the page is in order, ${what}`, { size }, async (page) => {
      await visit(page, "/setup");
      await page.getByText("journalctl -u blood-source").waitFor();
      await checkLooks(page);
      await field(page, "Setup code").fill("0000");
      await field(page, "Account name").fill("ada");
      await field(page, "Password").fill("short");
      await page.keyboard.press("Enter");
      await page.getByText("Use at least 12 characters.").waitFor();
      await checkLooks(page);
    });

  inPage("opening it leads to the setup", {}, async (page) => {
    // Browsers take what stands behind the # along.
    for (const path of ["/", "/user/login", `/#${CODE}`]) {
      await visit(page, path);
      assert.equal(new URL(page.url()).pathname, "/setup");
    }
    assert.equal(await field(page, "Setup code").inputValue(), CODE);
    assert.equal(await page.getByRole("link", { name: "Sign in" }).count(), 0);
  });

  inPage("a wrong code is said at its field", {}, async (page) => {
    await visit(page, "/setup#0000-0000-0000-0000-0000-0000");
    await field(page, "Account name").fill("ada");
    await field(page, "Password").fill(PASSWORD);
    await page.keyboard.press("Enter");
    await page.getByText("This code is not right.").waitFor();
    assert.equal(await focused(page), "code");
    const said = await field(page, "Setup code").evaluate(
      (input) =>
        document.getElementById(input.getAttribute("aria-describedby"))
          .textContent,
    );
    assert.match(said, /^This code is not right\./);
    // What was typed is still there.
    assert.equal(await field(page, "Password").inputValue(), PASSWORD);
  });

  // It stays open from here on, until somebody else is faster.
  let late;
  after(() => late?.context().close());
  it("another tab waits with the form", { timeout: 60_000 }, async () => {
    late = await openTab(browser, { address });
    await visit(late, `/setup#${CODE}`);
    await field(late, "Account name").fill("eve");
    await field(late, "Password").fill(PASSWORD);
  });

  inPage("the owner gets in, by keyboard", { size: PHONE }, async (page) => {
    await visit(page, `/setup#${CODE}`);
    await field(page, "Setup code").focus();
    // The explanation is on the way, and opens.
    await press(page, "Tab", "Enter");
    await page.getByText("journalctl -u blood-source").waitFor();
    await press(page, "Tab");
    assert.equal(await focused(page), "name");
    await page.keyboard.type("setup");
    await press(page, "Tab");
    await page.keyboard.type(PASSWORD);
    await press(page, "Enter");
    await page.getByText("This name is reserved.").waitFor();
    assert.equal(await focused(page), "name");
    await field(page, "Account name").fill("ada");
    await press(page, "Enter");
    await page.waitForURL(`${address}/`);
    await page.getByRole("button", { name: "Account: ada" }).waitFor();
    const who = await page.request.get("/api/blood-source/v1/session");
    assert.deepEqual(await who.json(), {
      name: "ada",
      full_name: "",
      is_admin: true,
    });
  });

  it("whoever comes too late hears so", { timeout: 60_000 }, async () => {
    await late.getByRole("button", { name: "Create administrator" }).click();
    await late.getByText("This server is already set up.").waitFor();
    assert.equal(await late.locator("form").count(), 0);
    await checkLooks(late);
    assert.deepEqual(late.problems, []);
    await late.locator("main").getByRole("link", { name: "Sign in" }).click();
    await field(late, "Password").waitFor();
  });
});
