// The page for administrators about work in the background, in a real browser. tasks.py has what is
// on its server. Tests that change something use tasks of their own, because all run side by side.
import assert from "node:assert/strict";
import { after, before, describe, it } from "node:test";
import {
  axeSource,
  DESKTOP,
  launch,
  openTab,
  PHONE,
  visit,
} from "./browser.mjs";

const { address, people } = JSON.parse(process.env.EXAMPLE);
const NARROW = { width: 320, height: 640 };
const HERE = "/admin/tasks";
const DATA = "**/api/blood-source/v1/page/admin/tasks*";

let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

function inPage(name, options, run) {
  it(name, { timeout: 60_000 }, async () => {
    const { who = "ada", ...rest } = options;
    const page = await openTab(browser, {
      address,
      cookie: people[who]?.cookie,
      ...rest,
    });
    page.on("dialog", (dialog) => page.problems.push(dialog.message()));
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

const part = (page, name) => page.getByRole("region", { name, exact: true });
const rows = (page, name) => part(page, name).getByRole("listitem");
const row = (page, text) => rows(page, "Tasks").filter({ hasText: text });

/** Changes what the server says about this page, for what is hard to have on a real one. */
const pretend = (page, change) =>
  page.route(DATA, async (route) => {
    const response = await route.fetch();
    const json = await response.json();
    change(json);
    await route.fulfill({
      json,
      headers: {
        "Blood-Source-Account": response.headers()["blood-source-account"],
      },
    });
  });
const withoutTasks = (json) =>
  Object.assign(json, {
    tasks: [],
    places: [],
    total: 0,
    counts: { waiting: 0, running: 0, failed: 0 },
  });

describe("the page about background work", { concurrency: 4 }, () => {
  for (const [name, size] of [
    ["desktop", DESKTOP],
    ["a phone", PHONE],
    ["a narrow phone", NARROW],
  ])
    inPage(
      `fits and is accessible on ${name}`,
      { size, touch: size !== DESKTOP },
      async (page) => {
        for (const path of [HERE, `${HERE}?state=waiting`, `${HERE}?page=9`]) {
          await visit(page, path);
          assert.equal(
            await page.locator("main h1").textContent(),
            "Background work",
          );
          const [inner, wide] = await page.evaluate(() => [
            innerWidth,
            document.documentElement.scrollWidth,
          ]);
          assert.ok(wide <= inner, `${wide} wide in a window of ${inner}`);
          await checkAxe(page);
        }
      },
    );

  inPage("nobody else sees it", { who: "bo" }, async (page) => {
    const response = await visit(page, HERE);
    assert.equal(response.status(), 404);
    assert.equal(await page.locator("main h1").textContent(), "Nothing here");
  });

  inPage("says what waits, runs and repeats, in words", {}, async (page) => {
    await visit(page, HERE);
    const running = row(page, "Merge when ready");
    await running.getByText("Try number 2, started").waitFor();
    assert.equal(await running.getByRole("button").count(), 0);
    assert.equal(
      await running
        .getByRole("link", { name: "ada/engine#12" })
        .getAttribute("href"),
      "/ada/engine/pulls/12",
    );
    const webhook = row(page, "Send a webhook");
    await webhook.getByText("3 tries so far, next one in 2").waitFor();
    await webhook
      .getByText("The last try failed: The other server did not answer")
      .waitFor();
    // A kind that nobody has words for goes by its name, as text.
    await row(page, "<img src=x onerror=alert(1)>")
      .getByText("1 try so far")
      .waitFor();
    // Where a webhook leads is nobody's business here.
    assert.ok(!(await page.content()).includes("hooks.example.org"));

    const cleaning = rows(page, "Scheduled tasks").filter({ hasText: "Clean up" });
    await cleaning.getByText("Worked", { exact: true }).waitFor();
    await cleaning.getByText("Every hour").waitFor();
    await cleaning.getByText("Next run in").waitFor();
    const packing = rows(page, "Scheduled tasks").filter({
      hasText: "Pack all repositories",
    });
    await packing.getByText("Only when somebody starts it").waitFor();
  });

  inPage("shows one state only", {}, async (page) => {
    await visit(page, HERE);
    await page
      .getByRole("navigation", { name: "Which tasks" })
      .getByRole("link", { name: "Running" })
      .click();
    await page.waitForURL("**/admin/tasks?state=running");
    await page.waitForFunction(
      () =>
        document.querySelectorAll("section:first-of-type .tasks > li")
          .length === 1,
    );
    await row(page, "Merge when ready").waitFor();
  });

  inPage("says that nothing waits", {}, async (page) => {
    await pretend(page, withoutTasks);
    await visit(page, HERE);
    await page.getByRole("status").getByText("Nothing waits.").waitFor();
    assert.equal(
      await page.getByRole("navigation", { name: "Which tasks" }).count(),
      0,
    );
    assert.equal(await page.getByText("failed").count(), 0);
    await checkAxe(page);
  });

  inPage(
    "says why something that repeats failed",
    { size: PHONE },
    async (page) => {
      await pretend(page, (json) => {
        withoutTasks(json);
        Object.assign(json.schedules[0], {
          last_result: "failed",
          last_error: "No space left",
          rule: "30 2 * * *",
        });
      });
      await visit(page, HERE);
      const first = rows(page, "Scheduled tasks").first();
      await first.getByText("Failed", { exact: true }).waitFor();
      await first.getByText("Reason: No space left").waitFor();
      await first.getByText("By the rule 30 2 * * *, in UTC").waitFor();
      await checkAxe(page);
    },
  );

  inPage("says what the worker does", { size: PHONE }, async (page) => {
    const minute = new Date(Date.now() - 180_000).toISOString();
    const states = [
      [{ whose: "none" }, "Not running", "The server starts one"],
      [{ whose: "service" }, "Ready", "It is a service of its own."],
      [{ whose: "server", waiting: 1 }, "Waiting", "Started by the server"],
      [
        {
          whose: "service",
          doing: {
            kind: "pack",
            since: minute,
            repository: { owner: "ada", name: "engine" },
          },
        },
        "Working",
        "Packing ada/engine, started 3 minutes ago",
      ],
      [
        {
          whose: "service",
          doing: { kind: "new", since: minute, repository: null },
        },
        "Working",
        "Started 3 minutes ago",
      ],
    ];
    let now;
    await pretend(page, (json) => {
      json.worker = { version: "1", since: null, doing: null, waiting: 0 };
      Object.assign(json.worker, now);
    });
    for (const [worker, state, words] of states) {
      now = worker;
      await visit(page, HERE);
      const here = rows(page, "Worker");
      await here.getByText(state, { exact: true }).waitFor();
      await here.getByText(words).waitFor();
    }
    await checkAxe(page);
  });

  inPage("says when a task could not be started", {}, async (page) => {
    await page.route("**/admin/tasks/*/run", (route) =>
      route.fulfill({ status: 404, json: { message: "gone" } }),
    );
    await visit(page, HERE);
    await row(page, "Send a webhook").getByRole("button").click();
    await page.getByRole("alert").locator(".notice").waitFor();
  });

  inPage("keeps its signs in forced colours", {}, async (page) => {
    await page.emulateMedia({
      forcedColors: "active",
      reducedMotion: "reduce",
    });
    await visit(page, HERE);
    const failed = part(page, "Tasks")
      .getByText("Failed", { exact: true })
      .last();
    await failed.waitFor();
    assert.ok((await failed.locator("svg").boundingBox()).width >= 20);
    const border = await page
      .locator(".notice.fail")
      .evaluate((e) => getComputedStyle(e).borderTopWidth);
    assert.notEqual(border, "0px");
  });
});

// One after the other: they count what failed.
describe("running something", { concurrency: 1 }, () => {
  inPage("runs a failed task again by keyboard", {}, async (page) => {
    await visit(page, HERE);
    await page.getByText("2 tasks failed.").waitFor();
    const order = await rows(page, "Tasks").allTextContents();
    assert.ok(
      order[0].includes("Failed") &&
        order[1].includes("Failed") &&
        order[2].includes("Running"),
    );
    await row(page, "No space left on device")
      .getByText("Stopped after 10 tries, 2 hours ago")
      .waitFor();

    const again = page.getByRole("button", {
      name: /^Run again Check the commits of merge requests Task \d+, for ada\/pumps$/,
    });
    // From the link of the notice, with Tab alone.
    await page.getByRole("link", { name: "Show what failed" }).focus();
    for (
      let n = 0;
      n < 12 && !(await again.evaluate((e) => e === document.activeElement));
      n += 1
    )
      await page.keyboard.press("Tab");
    assert.ok(
      await again.evaluate((e) => e === document.activeElement),
      "Tab does not reach the button",
    );
    await page.keyboard.press("Enter");
    await page.getByText("It begins as soon as it is its turn.").waitFor();
    // The server really does it, and the page notices by itself.
    await row(page, "No space left on device").waitFor({ state: "detached" });
    await page.getByText("1 task failed.").waitFor();
    // The button is gone, and the focus is still in this part of the page.
    await page.waitForFunction(
      () =>
        document.activeElement?.closest("section")?.querySelector("h2")
          ?.textContent === "Tasks",
    );
  });

  inPage(
    "runs the last failed one, and nothing is dark any more",
    { size: PHONE, touch: true },
    async (page) => {
      await visit(page, `${HERE}?state=failed`);
      await page
        .getByRole("button", { name: /^Run again Update merge requests/ })
        .tap();
      await page.getByRole("status").getByText("No task failed.").waitFor();
      assert.equal(await page.locator(".notice.fail").count(), 0);
    },
  );

  inPage("runs what repeats now", {}, async (page) => {
    await visit(page, HERE);
    const packing = rows(page, "Scheduled tasks").filter({
      hasText: "Pack all repositories",
    });
    await packing.getByText("Has not run yet").waitFor();
    const button = page.getByRole("button", {
      name: "Run now Pack all repositories",
    });
    await button.focus();
    await page.keyboard.press("Space");
    await packing
      .getByText("Worked", { exact: true })
      .waitFor({ timeout: 20_000 });
    assert.ok(await button.evaluate((e) => e === document.activeElement));
  });
});
