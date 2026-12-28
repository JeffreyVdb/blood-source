// Issues, labels and milestones in a real browser. example_issues.py has what is in ada/circuits.
// Tests that change something make an issue of their own, because all run side by side.
import assert from "node:assert/strict";
import { after, before, describe, it } from "node:test";
import { crc32, deflateSync } from "node:zlib";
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
const HOME = "/ada/circuits";
const API = `/api/v1/repos${HOME}`;

let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

function noDialogs(page) {
  page.on("dialog", (dialog) => {
    if (dialog.type() !== "beforeunload")
      page.problems.push(`dialog: ${dialog.message()}`);
    dialog.accept().catch(() => {});
  });
}

function inPage(name, options, run) {
  it(name, { timeout: 60_000 }, async () => {
    const { who, ...rest } = options;
    const page = await openTab(browser, {
      address,
      cookie: people[who]?.cookie,
      ...rest,
    });
    noDialogs(page);
    try {
      await run(page);
      assert.deepEqual(page.problems, []);
    } finally {
      await page.context().close();
    }
  });
}

async function checkAxe(page) {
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
}

/** What the API says to somebody, for setting things up and for looking afterwards. */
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
const open = async (who, title, body = "") =>
  (await api(who, "POST", `${API}/issues`, { title, body })).number;
const issue = (number) => api("ada", "GET", `${API}/issues/${number}`);
const comments = (number) =>
  api("ada", "GET", `${API}/issues/${number}/comments`);

const button = (page, name) => page.getByRole("button", { name, exact: true });
const link = (page, name) => page.getByRole("link", { name, exact: true });
const comment = (page) => page.getByRole("textbox", { name: "New comment" });
const says = (page, words) => page.getByText(words).first().waitFor();
const card = (page, words) =>
  page.locator(".text-card").filter({ hasText: words });
const menuOf = (card) => card.locator("> header > .icon-button");
const shown = (page, name) =>
  page.getByRole("button", { name, exact: true }).filter({ visible: true });
const focused = (page) =>
  page.evaluate(() => {
    const it = document.activeElement;
    return (
      it?.getAttribute("aria-label") ||
      it?.getAttribute("name") ||
      it?.textContent?.trim() ||
      it?.tagName
    );
  });
/** Until something is so. What the server has can come a little later than what one sees. */
async function until(what, is) {
  for (let left = 60; ; left -= 1) {
    const now = await what();
    if (is(now)) return now;
    assert.ok(left > 0, `still ${JSON.stringify(now)}`);
    await new Promise((done) => setTimeout(done, 100));
  }
}

const EVERYWHERE = [
  ["ada", `${HOME}/issues`],
  ["ada", `${HOME}/issues?state=closed&sort=oldest`],
  ["ada", `${HOME}/issues?labels=0&assignee=bo&author=nobody-at-all`],
  [undefined, `${HOME}/issues`],
  ["ada", `${HOME}/issues/2`],
  ["cleo", `${HOME}/issues/2`],
  [undefined, `${HOME}/issues/2`],
  ["ada", `${HOME}/issues/3`],
  ["bo", `${HOME}/issues/4`],
  ["ada", `${HOME}/issues/5`],
  ["cleo", `${HOME}/issues/10`],
  ["ada", `${HOME}/issues/new`],
  ["ada", `${HOME}/issues/new?template=broken.yaml`],
  ["cleo", `${HOME}/issues/new?template=idea.md`],
  ["ada", `${HOME}/issues/deleted`],
  ["ada", `${HOME}/labels`],
  ["cleo", `${HOME}/labels`],
  ["ada", `${HOME}/milestones`],
  [undefined, `${HOME}/milestones?state=closed`],
  ["ada", `${HOME}/settings/issues`],
  ["ada", "/org/blood-bank/settings/labels"],
  ["ada", "/issues"],
  ["bo", "/issues?type=created_by&state=closed"],
  ["ada", "/ada/engine/issues"],
];

describe("pages of issues", { concurrency: 6 }, () => {
  let pool;
  before(() => (pool = contextPool(browser, { address })));
  after(() => pool.close());
  for (const [who, path] of EVERYWHERE) {
    for (const [name, size] of [
      ["desktop", DESKTOP],
      ["phone", PHONE],
      ["a narrow phone", NARROW],
    ]) {
      it(
        `${path} for ${who ?? "nobody"} on ${name}`,
        { timeout: 60_000 },
        async () => {
          const page = await pool.open({
            cookie: people[who]?.cookie,
            size,
            touch: size !== DESKTOP,
          });
          noDialogs(page);
          try {
            await visit(page, path);
            const title = await page.locator("main h1").textContent();
            assert.ok(!/Nothing here|did not load|can't be shown/.test(title));
            const wide = await page.evaluate(
              () => document.documentElement.scrollWidth - innerWidth,
            );
            assert.ok(wide <= 0, `${wide} too wide`);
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

describe("the list", { concurrency: 4 }, () => {
  inPage(
    "is narrowed by label and by words, all in the address, and goes back",
    { who: "ada" },
    async (page) => {
      await visit(page, HOME);
      await page
        .getByRole("navigation", { name: "ada/circuits" })
        .getByRole("link", { name: /^Issues/ })
        .click();
      await says(page, "Water or plasma?");
      await button(page, "Label").click();
      const search = page.getByRole("searchbox", {
        name: "Search",
        exact: true,
      });
      await search.waitFor();
      await until(
        () => focused(page),
        (name) => name === "Search",
      );
      await search.fill("ide");
      // The labels may still be on their way.
      await page.locator(".option", { hasText: "idea" }).waitFor();
      await page.keyboard.press("ArrowDown");
      await page.keyboard.press("Enter");
      await page.waitForURL(/labels=\d+/);
      await says(page, "A gauge that shows nothing");
      await page.getByText("Water or plasma?").waitFor({ state: "detached" });
      const address = page.url();
      await page.getByRole("link", { name: /Remove.*idea/ }).click();
      await says(page, "Water or plasma?");
      await page.goBack();
      await page.getByText("Water or plasma?").waitFor({ state: "detached" });
      assert.equal(page.url(), address);
      await page
        .getByRole("searchbox", { name: "Search in issues" })
        .fill("nothing of the sort");
      await says(page, "No issue fits.");
      await page.waitForURL(/q=nothing/);
      await link(page, "Show all").click();
      await says(page, "Water or plasma?");
    },
  );

  inPage("shows what is closed, with why", { who: "bo" }, async (page) => {
    await visit(page, `${HOME}/issues`);
    await page.getByRole("link", { name: /^Closed/ }).click();
    await says(page, "Pump air instead");
    await page.waitForURL(/state=closed/);
    assert.ok(await page.getByText("Not planned").count());
  });

  inPage("of all repositories", { who: "bo" }, async (page) => {
    await visit(page, "/");
    await button(page, "Account bo")
      .or(page.locator(".account-button"))
      .first()
      .click();
    await link(page, "Your issues").click();
    await says(page, "Valve 7 opens again");
    await link(page, "Opened by you").click();
    await says(page, "A gauge that shows nothing");
    await page.waitForURL(/type=created_by/);
  });

  inPage(
    "says what to do when there are none",
    { who: "ada" },
    async (page) => {
      await visit(page, "/ada/engine/issues");
      await link(page, "New issue").first().click();
      await page.waitForURL(/\/ada\/engine\/issues\/new/);
    },
  );
});

describe("one issue", { concurrency: 4 }, () => {
  inPage(
    "is opened, answered, closed with a reason and opened again",
    { who: "bo" },
    async (page) => {
      await visit(page, `${HOME}/issues/new?template=blank`);
      await button(page, "Open the issue").click();
      assert.equal(await focused(page), "title");
      await page.getByLabel("Title").fill("The pump sings");
      await page.locator("[name=body]").fill("In **C sharp**.");
      await page.keyboard.press("Control+Enter");
      await page.waitForURL(/\/issues\/\d+$/);
      const number = Number(/\d+$/.exec(page.url())[0]);
      await page.locator("strong", { hasText: "C sharp" }).waitFor();

      await comment(page).fill("It stopped.");
      await button(page, "Comment and close").click();
      await shown(page, /^As not planned/).click();
      await says(page, "closed this as not planned");
      assert.equal(await comment(page).inputValue(), "");
      const [said] = await comments(number);
      assert.equal(said.body, "It stopped.");
      const now = await issue(number);
      assert.equal(now.state, "closed");

      await button(page, "Open it again").click();
      await says(page, "opened this again");
      assert.equal((await issue(number)).state, "open");
    },
  );

  inPage(
    "takes labels, people, a milestone and a date",
    { who: "ada" },
    async (page) => {
      const number = await open("cleo", "Sort me");
      await visit(page, `${HOME}/issues/${number}`);
      const facts = page.locator(".issue-facts");
      const edit = (at) =>
        facts.locator(".fact-choose").nth(at).locator("button").first();

      await edit(0).focus();
      await page.keyboard.press("Enter");
      await page.getByRole("checkbox", { name: /^bug/ }).click();
      await page.getByRole("checkbox", { name: /^idea/ }).click();
      await page.keyboard.press("Escape");
      await facts.locator(".fact-value").getByText("idea").waitFor();
      // The button that opened the list has the focus again.
      assert.ok(
        await edit(0).evaluate((it) => it === document.activeElement),
        await focused(page),
      );
      await until(
        () => issue(number),
        ({ labels }) => labels.length === 2,
      );

      await button(page, "Take it on").click();
      await facts.locator(".fact-value").getByText("Ada Fox").waitFor();
      await edit(2).click();
      await page.getByRole("radio", { name: /The large circuit/ }).click();
      await link(page, "The large circuit").first().waitFor();
      await edit(3).click();
      await page.getByRole("textbox", { name: "Due date" }).fill("2031-02-03");
      await page.keyboard.press("Enter");
      await facts.getByText("3 February 2031").waitFor();
      const now = await until(
        () => issue(number),
        (it) => it.due_date && it.milestone,
      );
      assert.deepEqual(
        [
          now.milestone.title,
          now.assignees[0].login,
          now.due_date.slice(0, 10),
        ],
        ["The large circuit", "ada", "2031-02-03"],
      );
      await says(page, /set the due date to/);
    },
  );

  inPage(
    "has the time that people spent on it",
    { who: "ada" },
    async (page) => {
      const number = await open("ada", "Paint the boiler");
      const second = await open("ada", "Dry the paint");
      await visit(page, `${HOME}/issues/${number}`);
      const facts = page.locator(".more-facts");
      await button(page, "Add time").click();
      const field = page.getByRole("textbox", { name: "Time spent" });
      await field.fill("90");
      await page.keyboard.press("Enter");
      await says(page, /Write a time from 1 second/);
      await field.fill("1h 30m");
      await page.keyboard.press("Enter");
      await says(page, /spent 1 hr 30 mins on this/);
      await button(page, "Change the estimate").click();
      await page
        .getByRole("textbox", { name: "How long it will take" })
        .fill("4h");
      await page.keyboard.press("Enter");
      await says(page, /estimated 4 hrs for this/);

      await button(page, "Start stopwatch").click();
      await says(page, /Your stopwatch started/);
      // Another page replaced this stopwatch while the first one was still open.
      const watch = `${API}/issues/${number}/stopwatch`;
      await api("ada", "DELETE", `${watch}/delete`);
      await api("ada", "POST", `${watch}/start`);
      await button(page, "Discard").click();
      await says(page, /another one is running now/);
      await visit(page, `${HOME}/issues/${second}`);
      await says(page, /Your stopwatch runs on Paint the boiler/);
      await button(page, "Start stopwatch").click();
      await says(page, /Your stopwatch started/);
      await button(page, "Discard").click();
      await button(page, "Start stopwatch").waitFor();

      await visit(page, `${HOME}/issues/${number}`);
      await facts.getByRole("button", { name: /show each entry$/ }).click();
      await button(page, /^Remove 1 hr 30 mins/).click();
      await says(page, /removed 1 hr 30 mins of their time/);
      await until(
        () => api("ada", "GET", `${API}/issues/${number}/times`),
        (all) => all.length === 1 && all[0].time < 60,
      );
    },
  );

  inPage(
    "waits for others, which are added and taken away",
    { who: "ada" },
    async (page) => {
      const number = await open("ada", "Fill the tank");
      const first = await open("ada", "Find the leak");
      await visit(page, `${HOME}/issues/${number}`);
      const facts = page.locator(".more-facts");
      const add = button(page, "Add what this waits for");
      const field = page.getByRole("combobox", {
        name: "Number, title or address",
      });
      await add.click();
      await field.fill("the leak");
      await page.keyboard.press("Enter");
      await says(page, /This is no number/);
      await field.fill(`#${first} Find the leak`);
      await page.keyboard.press("Enter");
      await facts.getByRole("link", { name: /Find the leak/ }).waitFor();
      await says(page, /made this wait for/);

      // It cannot be closed as done now, and says why.
      await button(page, "Close the issue").click();
      await page.getByRole("button", { name: /^As done/ }).click();
      await says(page, /This waits for 1 open issue or merge request/);

      await visit(page, `${HOME}/issues/${first}`);
      await facts.getByRole("link", { name: /Fill the tank/ }).waitFor();
      await button(page, "Remove “Fill the tank”").click();
      await says(page, /from waiting for this/);
      await until(
        () => api("ada", "GET", `${API}/issues/${number}/dependencies`),
        (all) => all.length === 0,
      );
    },
  );

  inPage(
    "has boxes that can be ticked, also by keyboard",
    { who: "bo" },
    async (page) => {
      const number = await open("bo", "Boxes", "- [ ] first\n- [ ] second");
      await visit(page, `${HOME}/issues/${number}`);
      const second = page.getByRole("checkbox").nth(1);
      await second.focus();
      await page.keyboard.press("Space");
      await until(
        () => issue(number),
        ({ body }) => body === "- [ ] first\n- [x] second",
      );
      // The text comes again from the server. The focus stays on the box.
      await until(
        () =>
          page
            .getByRole("checkbox")
            .nth(1)
            .evaluate((it) => it.checked && it === document.activeElement),
        Boolean,
      );
      // Somebody else changes the text before the next tick.
      await api("bo", "PATCH", `${API}/issues/${number}`, {
        body: "New words\n\n- [ ] first\n- [x] second",
      });
      await page.getByRole("checkbox").first().click();
      await says(page, "New words");
      const { body } = await issue(number);
      assert.ok(body.startsWith("New words"), body);
    },
  );

  inPage(
    "is pinned, locked, deleted and brought back",
    { who: "ada" },
    async (page) => {
      const number = await open("bo", "Here and gone");
      await visit(page, `${HOME}/issues/${number}`);
      const more = page.getByRole("button", { name: "More for this issue" });
      await more.click();
      await shown(page, "Lock the conversation").click();
      const dialog = page.getByRole("dialog");
      await dialog.getByRole("button", { name: /^Lock/ }).click();
      await until(
        () => issue(number),
        ({ is_locked }) => is_locked,
      );
      await more.click();
      await shown(page, "Delete the issue").click();
      await dialog.getByRole("button", { name: /^Delete/ }).click();
      await page.waitForURL(/\/issues$/);
      await page.getByRole("link", { name: /deleted issue/ }).click();
      const row = page
        .getByRole("listitem")
        .filter({ hasText: "Here and gone" });
      await row.getByRole("button", { name: /Bring back/ }).click();
      await until(
        () =>
          fetch(`${address}${API}/issues/${number}`).then(
            ({ status }) => status,
          ),
        (status) => status === 200,
      );
    },
  );

  inPage(
    "shows earlier versions and their differences",
    { who: "bo" },
    async (page) => {
      await visit(page, `${HOME}/issues/2`);
      await card(page, "So 90 it is?")
        .getByRole("button", { name: "Changed", exact: true })
        .click();
      const dialog = page.getByRole("dialog");
      await dialog.getByText("opens to late").waitFor();
      await checkAxe(page);
      await page.keyboard.press("Escape");
      assert.equal(await focused(page), "Changed");
    },
  );

  inPage(
    "with many comments shows those that were left out",
    { who: "ada" },
    async (page) => {
      await visit(page, `${HOME}/issues/12`);
      assert.equal(await page.getByText("Night 60: all quiet.").count(), 0);
      await link(page, "Show the next 50").click();
      await says(page, "Night 60: all quiet.");
      assert.equal(await page.getByText("Night 60: all quiet.").count(), 1);
      assert.equal(await page.getByText("Night 230: all quiet.").count(), 1);
      // The link to one of them finds it.
      const all = await comments(12);
      const one = all.find(({ body }) => body.startsWith("Night 120:"));
      await visit(page, `${HOME}/issues/12#issuecomment-${one.id}`);
      await says(page, "Night 120: all quiet.");
      await until(
        () =>
          page.getByText("Night 120: all quiet.").evaluate((it) => {
            const { top } = it.getBoundingClientRect();
            return top > 0 && top < innerHeight;
          }),
        Boolean,
      );
    },
  );

  inPage(
    "leads from one to the other without mixing them up",
    { who: "ada" },
    async (page) => {
      await visit(page, `${HOME}/issues/4`);
      await comment(page).fill("For number 4");
      await page
        .locator(".markdown, .rendered")
        .getByRole("link", { name: "#2" })
        .first()
        .click();
      await page
        .getByRole("heading", { name: /Valve 7 opens again/ })
        .waitFor();
      assert.equal(await comment(page).inputValue(), "");
      await page.goBack();
      await until(
        () => comment(page).inputValue(),
        (text) => text === "For number 4",
      );
      await button(page, "Throw it away").click();
      assert.equal(await comment(page).inputValue(), "");
    },
  );
});

describe("writing", { concurrency: 4 }, () => {
  inPage(
    "suggests people and issues, by keyboard and pointer",
    { who: "ada" },
    async (page) => {
      await visit(page, `${HOME}/issues/2`);
      const field = comment(page);
      await field.click();
      await page.keyboard.type("Ask @cl");
      await page.getByRole("option", { name: /cleo/ }).waitFor();
      await page.keyboard.press("Enter");
      assert.equal(await field.inputValue(), "Ask @cleo ");
      await page.keyboard.type("about #gauge");
      await page.getByRole("option", { name: /A gauge/ }).click();
      assert.equal(await field.inputValue(), "Ask @cleo about #1 ");
      await page.keyboard.type("@b");
      await page.getByRole("option", { name: /bo/ }).first().waitFor();
      await checkAxe(page);
      await page.keyboard.press("Escape");
      assert.equal(await page.getByRole("option").count(), 0);
      assert.equal(await field.inputValue(), "Ask @cleo about #1 @b");
    },
  );

  inPage(
    "has buttons for Markdown, goes back a step, and shows a preview",
    { who: "ada" },
    async (page) => {
      await visit(page, `${HOME}/issues/2`);
      const field = comment(page);
      await field.fill("strong words");
      await field.evaluate((it) => it.setSelectionRange(0, 6));
      await page.keyboard.press("Control+b");
      assert.equal(await field.inputValue(), "**strong** words");
      await page.keyboard.press("Control+z");
      assert.equal(await field.inputValue(), "strong words");
      const tools = page.locator(".new-comment").getByRole("toolbar");
      await tools.getByRole("button").first().focus();
      // The last one attaches files.
      await page.keyboard.press("End");
      await page.keyboard.press("ArrowLeft");
      await page.keyboard.press("Enter");
      assert.match(await field.inputValue(), /^- \[ \] strong words/);
      await button(page, "Preview").click();
      const look = page.getByRole("region", { name: "Preview" });
      await look.getByRole("checkbox").waitFor();
      await checkAxe(page);
      await button(page, "Write").click();
      await until(
        () => focused(page),
        (name) => name === "comment",
      );
    },
  );

  inPage(
    "loses nothing when the server is gone, and nothing on leaving the page",
    { who: "ada" },
    async (page) => {
      const number = await open("ada", "Slow and broken");
      await visit(page, `${HOME}/issues/${number}`);
      await page.route("**/comments", (route) => route.abort());
      await comment(page).fill("Three lines that took an hour");
      await button(page, "Comment").click();
      await says(page, "The server is not responding.");
      assert.equal(
        await comment(page).inputValue(),
        "Three lines that took an hour",
      );
      // The console names the request that never arrived.
      page.problems = page.problems.filter((it) => !/ERR_FAILED/.test(it));
      await page.unroute("**/comments");

      await visit(page, `${HOME}/issues`);
      await visit(page, `${HOME}/issues/${number}`);
      await says(page, "This is what you wrote and did not send");
      assert.equal(
        await comment(page).inputValue(),
        "Three lines that took an hour",
      );
      await button(page, "Comment").click();
      await card(page, "Three lines that took an hour").waitFor();
      assert.equal((await comments(number)).length, 1);
      await visit(page, `${HOME}/issues/${number}`);
      assert.equal(await comment(page).inputValue(), "");
    },
  );

  it(
    "is kept for the account that wrote it only",
    { timeout: 60_000 },
    async () => {
      const page = await openTab(browser, {
        address,
        cookie: people.ada.cookie,
      });
      try {
        await visit(page, `${HOME}/issues/2`);
        await comment(page).fill("Only for ada");
        await savedDraft(page, "Only for ada");
        const [name, value] = people.bo.cookie.split("=");
        await page.context().addCookies([{ name, value, url: address }]);
        await visit(page, `${HOME}/issues/2`);
        assert.equal(await comment(page).inputValue(), "");
      } finally {
        await page.context().close();
      }
    },
  );

  inPage(
    "shows both when two people change the same text",
    { who: "bo" },
    async (page) => {
      const number = await open("bo", "Two pens", "one\ntwo\nthree");
      await visit(page, `${HOME}/issues/${number}`);
      const text = page.locator(".text-card").first();
      await menuOf(text).click();
      await shown(page, "Change the text").click();
      const field = text.locator("textarea");
      await field.fill("one\ntwo by bo\nthree");
      await api("ada", "PATCH", `${API}/issues/${number}`, {
        body: "one\ntwo\nthree by ada",
      });
      await button(page, "Save").click();
      const both = page.getByRole("alert", { name: /changed/i });
      await both.getByText("three by ada").waitFor();
      await both.getByText("two by bo").waitFor();
      assert.equal((await issue(number)).body, "one\ntwo\nthree by ada");
      assert.equal(await field.inputValue(), "one\ntwo by bo\nthree");
      await checkAxe(page);
      await field.fill("one\ntwo by bo\nthree by ada");
      await text.locator("button[type=submit]").click();
      await field.waitFor({ state: "detached" });
      await text.getByText("two by bo").waitFor();
      assert.equal((await issue(number)).body, "one\ntwo by bo\nthree by ada");
    },
  );

  inPage(
    "a form of a template asks for what is missing and is sent as Markdown",
    { who: "cleo" },
    async (page) => {
      await visit(page, `${HOME}/issues/new/choose`);
      await page.waitForURL(/\/issues\/new$/);
      assert.equal(await page.getByText("has a mistake").count(), 0);
      await link(page, "Something is broken").click();
      await page.getByLabel("Title").fill("Broken: the whistle");
      await button(page, "Open the issue").click();
      await says(page, "Please answer this.");
      assert.equal(
        await page
          .getByLabel(/^Version/)
          .evaluate((it) => it === document.activeElement),
        true,
      );
      await page.getByLabel(/^Version/).fill("0.3");
      await page.getByLabel(/^Circuit/).selectOption({ label: "Large" });
      await page.getByLabel(/^What happened/).fill("Silence");
      await page.getByRole("checkbox").first().check();
      await page.getByLabel("In a few words").fill("No!");
      await button(page, "Open the issue").click();
      await says(page, "This has to fit the pattern");
      // An expression that never ends does not hold up the page, and stops nobody.
      await page.getByLabel("In a few words").fill(`${"a".repeat(60)}!`);
      await button(page, "Open the issue").click();
      const asked = Date.now();
      await page.evaluate(() => document.title);
      assert.ok(Date.now() - asked < 1000, "the page stands still");
      await page.waitForURL(/\/issues\/\d+$/);
      const { body, labels } = await issue(/\d+$/.exec(page.url())[0]);
      assert.match(body, /### Version\s+0\.3/);
      assert.match(body, /Large/);
      assert.deepEqual(
        labels.map(({ name }) => name),
        ["bug"],
      );
    },
  );

  inPage("begins with what the address says", { who: "ada" }, async (page) => {
    await visit(
      page,
      `${HOME}/issues/new?title=From%20a%20link&body=Some%20words&labels=bug`,
    );
    assert.equal(await page.getByLabel("Title").inputValue(), "From a link");
    assert.equal(await page.locator("[name=body]").inputValue(), "Some words");
    await page.locator(".issue-facts").getByText("bug").waitFor();
  });
});

describe("by keyboard only", () => {
  inPage("opens, labels and closes an issue", { who: "ada" }, async (page) => {
    const press = async (...keys) => {
      for (const key of keys) await page.keyboard.press(key);
    };
    /** Goes on with Tab until something has the focus, and fails if that takes too long. */
    const tabTo = async (name) => {
      for (let left = 60; left > 0; left -= 1) {
        await press("Tab");
        const now = await focused(page);
        assert.notEqual(now, "BODY", "the focus is lost");
        if (name.test(now)) return;
      }
      assert.fail(`Tab does not lead to ${name}`);
    };
    await visit(page, `${HOME}/issues`);
    await press("n");
    await page.getByText("What is it about?").waitFor();
    await tabTo(/^Something else$/);
    await press("Enter");
    await page.getByLabel("Title").waitFor();
    await tabTo(/^title$/);
    await page.keyboard.type("Without a mouse");
    await tabTo(/^body$/);
    await page.keyboard.type("- one");
    await press("Enter");
    await page.keyboard.type("two");
    assert.equal(
      await page.locator("[name=body]").inputValue(),
      "- one\n- two",
    );
    await press("Control+Enter");
    await page.waitForURL(/\/issues\/\d+$/);
    const number = Number(/\d+$/.exec(page.url())[0]);
    await page.getByRole("heading", { name: /Without a mouse/ }).waitFor();

    await tabTo(/^Choose labels$/);
    await press("Enter");
    await page.getByRole("checkbox", { name: /^bug/ }).waitFor();
    await press("ArrowDown", "Space", "Escape");
    await until(
      () => issue(number),
      ({ labels }) => labels.length === 1,
    );
    assert.equal(await focused(page), "Choose labels");
    await tabTo(/^Close the issue$/);
    await press("Enter", "ArrowDown", "Enter");
    await says(page, "closed this as done");
    assert.equal((await issue(number)).state, "closed");
    // The button has become another one, and the focus is still somewhere.
    await until(
      () => focused(page),
      (name) => name !== "BODY",
    );
  });
});

describe("labels and milestones", { concurrency: 4 }, () => {
  inPage(
    "a label is made, changed and deleted",
    { who: "ada" },
    async (page) => {
      await visit(page, `${HOME}/labels`);
      await button(page, "New label").click();
      const dialog = page.getByRole("dialog");
      await dialog.getByLabel("Name").fill("for a test");
      await dialog.getByRole("button", { name: "Create the label" }).click();
      const row = page.getByRole("listitem").filter({ hasText: "for a test" });
      await row.waitFor();
      await row.getByRole("button").first().click();
      await shown(page, "Change").click();
      await dialog.getByLabel("Description").fill("Goes away again");
      await dialog.getByRole("button", { name: "Save" }).click();
      await row.getByText("Goes away again").waitFor();
      await row.getByRole("button").first().click();
      await shown(page, "Delete the label").click();
      await dialog.getByText("This cannot be undone.").waitFor();
      await dialog.getByRole("button", { name: "Delete the label" }).click();
      await row.waitFor({ state: "detached" });
      assert.notEqual(await focused(page), "BODY");
    },
  );

  inPage(
    "a milestone is made, closed and deleted, and its old address works",
    { who: "ada" },
    async (page) => {
      await visit(page, `${HOME}/milestones`);
      await button(page, "New milestone").click();
      const dialog = page.getByRole("dialog");
      await dialog.getByLabel("Name").fill("Test the vessel");
      await dialog.getByLabel("Due date").fill("2032-01-02");
      await dialog
        .getByRole("button", { name: "Create the milestone" })
        .click();
      const row = page
        .getByRole("listitem")
        .filter({ hasText: "Test the vessel" });
      await row.getByText("2 January 2032").waitFor();
      const [{ id }] = await api(
        "ada",
        "GET",
        `${API}/milestones?name=Test%20the%20vessel`,
      );
      await row.getByRole("button").first().click();
      await page
        .locator(".menu:popover-open")
        .getByText(/^Close/)
        .click();
      await row.waitFor({ state: "detached" });
      await visit(page, `${HOME}/milestone/${id}`);
      await page.waitForURL(new RegExp(`/issues\\?milestone=${id}$`));
      await visit(page, `${HOME}/milestones?state=closed`);
      await row.getByRole("button").first().click();
      await page
        .locator(".menu:popover-open")
        .getByText(/^Delete/)
        .click();
      await dialog.getByRole("button", { name: /^Delete/ }).click();
      await row.waitFor({ state: "detached" });
    },
  );
});

describe("rights", { concurrency: 4 }, () => {
  inPage("a stranger can read and nothing else", {}, async (page) => {
    await visit(page, `${HOME}/issues/2`);
    for (const none of [
      "textarea",
      ".fact-choose button",
      ".reaction-add",
      ".issue-title button",
    ])
      assert.equal(await page.locator(none).count(), 0, none);
    assert.equal(
      await page.locator("main input[type=checkbox]:enabled").count(),
      0,
    );
    await visit(page, `${HOME}/labels`);
    assert.equal(await button(page, "New label").count(), 0);
    await visit(page, `${HOME}/issues`);
    assert.equal(await link(page, "New issue").count(), 0);
  });

  inPage(
    "who may only read opens issues and changes their own",
    { who: "cleo" },
    async (page) => {
      await visit(page, `${HOME}/issues/1`);
      assert.equal(await page.locator(".fact-choose button").count(), 0);
      assert.equal(await button(page, "Change the title").count(), 0);
      assert.equal(await button(page, "Close the issue").count(), 0);
      assert.equal(await comment(page).count(), 1);
      await visit(page, `${HOME}/issues/2`);
      assert.equal(await button(page, "Change the title").count(), 1);
      // Locked: only those who manage it can say more.
      await visit(page, `${HOME}/issues/10`);
      assert.equal(await comment(page).count(), 0);
      await visit(page, `${HOME}/issues/deleted`);
      await says(page, /Nothing here|do not have permission/);
    },
  );

  inPage("hostile words stay words", { who: "ada" }, async (page) => {
    for (const path of ["issues", "issues/3", "issues/deleted"]) {
      await visit(page, `${HOME}/${path}`);
      const bad = await page.evaluate(
        () =>
          document.querySelectorAll(
            'main script, main iframe, main [onerror], main [onclick], main style, main a[href^="javascript:" i], main form[action]',
          ).length,
      );
      assert.equal(bad, 0);
    }
  });
});

describe("settings", () => {
  inPage("switch issues off and on again", { who: "ada" }, async (page) => {
    const home = "/ada/engine";
    const tab = page.getByRole("link", { name: /^Issues \d/ });
    await visit(page, `${home}/settings/issues`);
    await page.getByRole("radio", { name: "No issues" }).check();
    await button(page, "Save").click();
    await until(
      () => api("ada", "GET", `/api/v1/repos${home}`),
      ({ has_issues }) => !has_issues,
    );
    await tab.waitFor({ state: "detached" });
    await page.getByRole("radio", { name: /^On this server/ }).check();
    await button(page, "Save").click();
    await until(
      () => api("ada", "GET", `/api/v1/repos${home}`),
      ({ has_issues }) => has_issues,
    );
  });

  inPage("have the issues somewhere else", { who: "ada" }, async (page) => {
    const home = "/ada/engine";
    const tracker = async () =>
      (await api("ada", "GET", `/api/v1/repos${home}`)).external_tracker;
    await visit(page, `${home}/settings/issues`);
    await page.getByRole("radio", { name: /^In another tracker/ }).check();
    // What is wrong shows at its field.
    await page
      .getByLabel("Address of the tracker")
      .fill("https://tracker.example/engine");
    await page
      .getByLabel("Address of an issue")
      .fill("https://tracker.example/engine/all");
    await button(page, "Save").click();
    await page.locator("#tracker-format[aria-invalid=true]:focus").waitFor();
    assert.equal(await tracker(), null);
    await page
      .getByLabel("Address of an issue")
      .fill("https://tracker.example/engine/{index}");
    await page.getByRole("radio", { name: /^Another way/ }).check();
    await page
      .getByRole("textbox", { name: "Regular expression" })
      .fill("ENG-(\\d+)");
    await button(page, "Save").click();
    const kept = await until(tracker, Boolean);
    assert.deepEqual(kept, {
      external_tracker_url: "https://tracker.example/engine",
      external_tracker_format: "https://tracker.example/engine/{index}",
      external_tracker_style: "regexp",
      external_tracker_regexp_pattern: "ENG-(\\d+)",
    });
    const tab = page
      .getByRole("link", { name: "Issues", exact: true })
      .and(page.locator('[href="https://tracker.example/engine"]'));
    await tab.waitFor();
    assert.match(await tab.getAttribute("rel"), /noopener noreferrer/);
    // The page knows it again after a visit elsewhere.
    await visit(page, `${home}/settings/issues`);
    assert.equal(
      await page
        .getByRole("textbox", { name: "Regular expression" })
        .inputValue(),
      "ENG-(\\d+)",
    );
    await page.getByRole("radio", { name: /^On this server/ }).check();
    await button(page, "Save").click();
    await until(tracker, (now) => now === null);
    await tab.waitFor({ state: "detached" });
  });
});

/** A grey picture. */
function png(width, height) {
  const part = (type, data) => {
    const body = Buffer.concat([Buffer.from(type), data]);
    const [size, sum] = [Buffer.alloc(4), Buffer.alloc(4)];
    size.writeUInt32BE(data.length);
    sum.writeUInt32BE(crc32(body));
    return Buffer.concat([size, body, sum]);
  };
  const head = Buffer.from([0, 0, 0, 0, 0, 0, 0, 0, 8, 0, 0, 0, 0]);
  head.writeUInt32BE(width, 0);
  head.writeUInt32BE(height, 4);
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    part("IHDR", head),
    part("IDAT", deflateSync(Buffer.alloc((width + 1) * height, 120))),
    part("IEND", Buffer.alloc(0)),
  ]);
}
const file = (name, buffer, mimeType = "application/octet-stream") => ({
  name,
  mimeType,
  buffer,
});
/** Gives files to an element as somebody does who drops or pastes them. */
const hand = (locator, type, files, words) =>
  locator.evaluate(
    (element, { type, files, words }) => {
      const data = new DataTransfer();
      for (const { name, bytes } of files)
        data.items.add(new File([new Uint8Array(bytes)], name));
      if (words) data.setData("text/plain", words);
      const options = { bubbles: true, cancelable: true };
      return !element.dispatchEvent(
        type === "paste"
          ? new ClipboardEvent(type, { ...options, clipboardData: data })
          : new DragEvent(type, { ...options, dataTransfer: data }),
      );
    },
    {
      type,
      words,
      files: files.map(({ name, buffer }) => ({ name, bytes: [...buffer] })),
    },
  );

describe("files", { concurrency: 4 }, () => {
  inPage(
    "come into a comment by button, by dropping and by pasting, in their order",
    { who: "ada" },
    async (page) => {
      const number = await open("ada", "With pictures");
      await visit(page, `${HOME}/issues/${number}`);
      const field = comment(page);
      await field.fill("Before\nAfter");
      await field.evaluate((it) => it.setSelectionRange(6, 6));
      const box = page.locator(".new-comment .writing-box");
      await box
        .locator("input[type=file]")
        .setInputFiles([
          file("one [1].png", png(900, 300)),
          file("log.txt", Buffer.from("words")),
        ]);
      const lines = async () => (await field.inputValue()).split("\n");
      const name = String.raw`!\[one \\\[1\\\]\.png\]\(\/attachments\/[0-9a-f-]{36}\)`;
      const both = new RegExp(
        String.raw`^Before\n${name}\n\[log\.txt\]\(\/attachments\/[0-9a-f-]{36}\)\nAfter$`,
      );
      await until(
        () => field.inputValue(),
        (text) => both.test(text),
      );
      await until(
        () => focused(page),
        (name) => name === "comment",
      );

      assert.ok(await hand(box, "dragover", [file("two.png", png(40, 40))]));
      await page.getByText("Drop files here to attach them").waitFor();
      await field.evaluate((it) =>
        it.setSelectionRange(it.value.length, it.value.length),
      );
      assert.ok(await hand(box, "drop", [file("two.png", png(40, 40))]));
      await until(lines, (all) => all[4]?.startsWith("![two.png]("));
      assert.equal(
        await page.getByText("Drop files here to attach them").count(),
        0,
      );
      assert.ok(await hand(field, "paste", [file("image.png", png(30, 30))]));
      await until(lines, (all) => all[5]?.startsWith("![image.png]("));
      // From a table come words, and a picture of them.
      assert.equal(
        await hand(field, "paste", [file("image.png", png(3, 3))], "a\tb"),
        false,
      );
      await checkAxe(page);

      await button(page, "Comment").click();
      const said = card(page, "Before");
      const first = said.getByRole("img", { name: "one [1].png" });
      await first.waitFor();
      assert.deepEqual(
        [await first.getAttribute("width"), await first.getAttribute("height")],
        ["900", "300"],
      );
      await until(
        () => first.evaluate((it) => it.naturalWidth),
        (width) => width === 900,
      );
      assert.equal(await said.getByRole("img").count(), 3);
      const link = said.getByRole("link", { name: "log.txt" });
      await link.click();
      await page.waitForURL(/\/attachments\//);
      assert.equal(await page.locator("body").innerText(), "words");
    },
  );

  inPage(
    "are waited for, can be left out, and say why they did not arrive",
    { who: "ada" },
    async (page) => {
      const number = await open("ada", "With slow files");
      await visit(page, `${HOME}/issues/${number}`);
      let go;
      const gate = new Promise((resolve) => (go = resolve));
      let asked = 0;
      await page.route("**/attachments?name=*", async (route) => {
        asked += 1;
        if (asked === 1) await gate;
        if (asked === 2) return route.abort();
        await route.continue();
      });
      const field = comment(page);
      const input = page.locator(".new-comment input[type=file]");
      await field.fill("Look: ");
      await input.setInputFiles([
        file("slow.txt", Buffer.from("a")),
        file("lost.txt", Buffer.from("b")),
        file("unwanted.txt", Buffer.from("c")),
      ]);
      await button(page, "Leave out unwanted.txt").click();
      // Whoever goes on typing keeps their place, and the file its own.
      await field.press("End");
      await page.keyboard.type("what a file");
      await button(page, "Comment").click();
      await says(page, "A file is still on its way.");
      await checkAxe(page);
      assert.equal((await comments(number)).length, 0);
      await field.focus();
      go();
      await until(
        () => field.inputValue(),
        (text) =>
          /^Look: \n\[slow\.txt\]\(\/attachments\/[^)]+\)\nwhat a file$/.test(
            text,
          ),
      );
      await page.keyboard.type("!");
      assert.match(await field.inputValue(), /what a file!$/);
      await says(page, "The server is not responding.");
      page.problems = page.problems.filter((it) => !/ERR_FAILED/.test(it));
      await button(page, "Try again").click();
      await until(
        () => field.inputValue(),
        (text) => text.includes("[lost.txt](/attachments/"),
      );
      assert.equal(asked, 3);
      assert.equal(await page.locator(".uploads").count(), 0);

      await input.setInputFiles({
        ...file("huge.bin", Buffer.alloc(0)),
        buffer: Buffer.alloc(49e6),
      });
      await until(
        () => field.inputValue(),
        (text) => text.includes("[huge.bin](/attachments/"),
      );
    },
  );

  inPage(
    "that a program attached are listed below, can go and come back",
    { who: "ada" },
    async (page) => {
      const number = await open("ada", "From a program", "Nothing here");
      for (const [name, data] of [
        ["shot.png", png(500, 200)],
        ["<b>trace.txt", Buffer.from("trace")],
      ]) {
        const body = new FormData();
        body.append("attachment", new Blob([data]), name);
        const answer = await fetch(
          `${address}${API}/issues/${number}/assets?name=${encodeURIComponent(name)}`,
          {
            method: "POST",
            body,
            headers: { Authorization: `token ${people.ada.token}` },
          },
        );
        assert.equal(answer.status, 201);
      }
      await visit(page, `${HOME}/issues/${number}`);
      const list = page.getByRole("region", { name: "Attached files" });
      await list.getByRole("link", { name: "<b>trace.txt" }).waitFor();
      await until(
        () => list.locator("img").evaluate((it) => it.naturalWidth),
        (width) => width > 0,
      );
      await checkAxe(page);
      await button(page, "Delete shot.png").click();
      await button(page, "Bring it back").waitFor();
      assert.equal((await issue(number)).assets.length, 1);
      await button(page, "Bring it back").click();
      await list.getByRole("link", { name: "shot.png" }).waitFor();
      assert.equal((await issue(number)).assets.length, 2);
    },
  );
});
