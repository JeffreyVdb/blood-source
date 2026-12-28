// The pages of Actions in a real browser. actions.py has what is on its server, and plays the machines until then.
// Jobs that still run get their lines from here. Tests that change something use a repository of their own,
// because all run side by side.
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
const { open, second, lines } = people.actions;
const NARROW = { width: 320, height: 640 };
const RUN = `/ada/engine/actions/runs/${second}`;
/** The log with colours, a group, and a line that wants to be markup. */
const JOB = `${RUN}/jobs/3`;
const jobOf = (name) => `/ada/${name}/actions/runs/1/jobs/0`;

let browser;
let pool;
before(async () => {
  browser = await launch();
  pool = contextPool(browser, { address });
});
after(async () => {
  await pool.close();
  await browser.close();
});

/** A test in a page of its own. `alone` gives it a context of its own too, for what it changes there. */
function inPage(name, options, run) {
  it(name, { timeout: 60_000 }, async () => {
    const { who = "ada", alone, ...rest } = options;
    const cookie = people[who]?.cookie;
    const page = alone
      ? await openTab(browser, { address, cookie, ...rest })
      : await pool.open({ cookie, ...rest });
    page.on("dialog", (dialog) => {
      page.problems.push(`dialog: ${dialog.message()}`);
      void dialog.accept();
    });
    try {
      await run(page);
      assert.deepEqual(page.problems, []);
    } finally {
      await (alone ? page.context() : page).close();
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

async function checkWidth(page) {
  const [inner, wide] = await page.evaluate(() => [
    innerWidth,
    document.documentElement.scrollWidth,
  ]);
  assert.ok(wide <= inner, `${wide} wide in a window of ${inner}`);
}

const ask = async (path, { who = "ada", method = "GET", body } = {}) => {
  const response = await fetch(address + path, {
    method,
    headers: {
      Authorization: `token ${people[who].token}`,
      "Content-Type": "application/json",
    },
    body: body && JSON.stringify(body),
  });
  const text = await response.text();
  assert.ok(response.ok, `${method} ${path}: ${response.status} ${text}`);
  return text ? JSON.parse(text) : undefined;
};

/** What the machine of a job that runs says. */
const asMachine = async (name, what, body) => {
  const { job, token } = open[name];
  const response = await fetch(
    `${address}/api/blood-source/v1/runner/jobs/${job}/${what}`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    },
  );
  assert.equal(response.status, 200, await response.text());
};
const print = async (name, ...texts) => {
  await asMachine(name, "lines", {
    first: open[name].next,
    lines: texts.map((text) => [Date.now(), 1, text]),
  });
  open[name].next += texts.length;
};
const finish = (name, result = "success") =>
  asMachine(name, "finish", {
    result,
    outputs: {},
    lines: open[name].next,
    steps: [
      {
        number: 0,
        name: "Look around",
        state: "done",
        result: "success",
        first_line: 0,
        lines: 1,
      },
      {
        number: 1,
        name: "Test",
        state: "done",
        result,
        first_line: 1,
        lines: open[name].next - 1,
      },
    ],
  });

const line = (page, text) => page.locator(".act-line", { hasText: text });
/** A page that asks for new lines is never quiet. */
const visitLive = async (page, name) => {
  await page.goto(jobOf(name));
  await line(page, "test 3 passed").first().waitFor();
};
const inSight = (locator) =>
  locator.evaluate((element) => {
    const { top, bottom } = element.getBoundingClientRect();
    return top >= 0 && bottom <= innerHeight;
  });
async function until(look, why) {
  const end = Date.now() + 15_000;
  while (!(await look())) {
    assert.ok(Date.now() < end, why);
    await new Promise((resolve) => setTimeout(resolve, 50));
  }
}

describe("the pages of Actions", { concurrency: 4 }, () => {
  for (const [name, size] of [
    ["desktop", DESKTOP],
    ["a phone", PHONE],
    ["a narrow phone", NARROW],
  ])
    inPage(
      `fit and are accessible on ${name}`,
      { size, touch: size !== DESKTOP },
      async (page) => {
        for (const path of [
          "/ada/engine/actions",
          "/ada/engine/actions/workflows",
          RUN,
          JOB,
          "/ada/careful/actions/runs/2",
          "/ada/careful/pulls/1",
          "/ada/bare/actions",
          "/ada/off/actions",
          "/ada/nobody/actions/runs/1",
          "/ada/engine/settings/actions",
          "/ada/engine/settings/secrets",
          "/ada/engine/settings/runners",
          "/org/blood-bank/settings/secrets",
          "/org/blood-bank/settings/runners",
          "/user/settings/secrets",
          "/admin/runners",
        ]) {
          await visit(page, path);
          await checkWidth(page);
          await checkAxe(page);
        }
      },
    );

  inPage("narrow the list of runs down", {}, async (page) => {
    await visit(page, "/ada/engine/actions");
    const runs = page.getByRole("list", { name: "Runs" });
    assert.equal(await runs.getByRole("listitem").count(), 4);
    await page.getByRole("button", { name: "State: All states" }).click();
    await page.getByRole("link", { name: "Passed", exact: true }).click();
    await page.waitForURL("**/actions?state=success");
    await until(
      async () => (await runs.getByRole("listitem").count()) === 1,
      "the filter does nothing",
    );
    await page.getByRole("button", { name: /^Person/ }).click();
    await page.getByRole("link", { name: "Bo Lind", exact: true }).click();
    await page.getByText("No run fits these filters.").waitFor();
    await page.getByRole("link", { name: "Show all runs" }).click();
    await until(
      async () => (await runs.getByRole("listitem").count()) === 4,
      "the filters stay",
    );
  });

  inPage("say what a run did and what needs what", {}, async (page) => {
    await visit(page, "/ada/engine/actions");
    await page
      .getByRole("link", { name: "Close the valve before the pump" })
      .first()
      .click();
    await page.waitForURL(`**${RUN}`);
    const jobs = page.getByRole("region", { name: "Jobs" });
    assert.deepEqual(
      (await jobs.locator(".entry-name").allTextContents()).map((t) =>
        t.trim(),
      ),
      ["build", "test (low)", "test (high)", "publish"],
    );
    await jobs.getByText("after test (low), test (high)").waitFor();
    await jobs.getByText("A job that it needs didn’t pass.").waitFor();
    // Words of programs are text, and Markdown is what the server made of it.
    await page
      .getByRole("region", { name: "Annotations" })
      .getByText("<script>alert(2)</script>")
      .waitFor();
    const summary = page.getByRole("region", { name: "Summary" });
    await summary.getByRole("table").waitFor();
    assert.equal(
      await summary.locator("script, [onerror], a[href^=javascript]").count(),
      0,
    );
    const artifacts = page.getByRole("region", { name: "Artifacts" });
    const [file] = await Promise.all([
      page.waitForEvent("download"),
      artifacts.getByRole("link", { name: "report" }).click(),
    ]);
    assert.equal(file.suggestedFilename(), "report.zip");
  });

  inPage("show the log of a job in colours and as text", {}, async (page) => {
    await visit(page, JOB);
    await line(page, "FAIL the pressure falls").waitFor();
    assert.equal(
      await line(page, "FAIL").locator(".ansi-red").textContent(),
      "FAIL",
    );
    await line(page, "<script>alert(2)</script> is only text").waitFor();
    assert.equal(
      await page
        .locator(".act-line img, .act-line script, .act-text a")
        .count(),
      0,
    );
    await line(page, /Error.*2 of 214 tests failed/).waitFor();
    // The group.
    const group = page.getByRole("button", { name: "Environment" });
    assert.equal(await group.getAttribute("aria-expanded"), "true");
    await group.click();
    await until(
      async () => (await line(page, "PART_7=7").count()) === 0,
      "the group stays open",
    );
    // The step, with the keyboard.
    const step = page.getByRole("button", { name: /Test/ }).last();
    await step.focus();
    await page.keyboard.press("Enter");
    await until(
      async () => (await page.locator(".act-line").count()) === 0,
      "the step stays open",
    );
    const [file] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("link", { name: "Download the log" }).click(),
    ]);
    const { readFile } = await import("node:fs/promises");
    assert.match(await readFile(await file.path(), "utf8"), /PART_7=7/);
  });

  inPage("give each line an address", {}, async (page) => {
    await visit(page, JOB);
    await page.getByRole("link", { name: "Line 34", exact: true }).click();
    await page.waitForURL("**/jobs/3#L34");
    await page
      .getByRole("link", { name: "Line 36", exact: true })
      .click({ modifiers: ["Shift"] });
    await page.waitForURL("**/jobs/3#L34-L36");
    assert.equal(await page.locator(".act-line.marked").count(), 3);
    // Somebody else opens it, also far down in a long log whose steps are folded.
    await page.goto(`${jobOf("long")}#L70000`);
    const there = page.locator(".act-line.marked");
    await there.getByText("line 69499 of a long log").waitFor();
    assert.ok(await inSight(there));
  });

  inPage("keep a log of a hundred thousand lines fast", {}, async (page) => {
    await visit(page, jobOf("long"));
    const step = page.getByRole("button", { name: /Test/ }).last();
    await step.click();
    await line(page, "line 0 of a long log").waitFor();
    const high = await page.evaluate(
      () => document.documentElement.scrollHeight,
    );
    assert.ok(high > (lines - 500) * 24, `only ${high} high`);
    for (const part of [0.3, 0.9, 0.5]) {
      await page.evaluate(
        (part) =>
          window.scrollTo(0, document.documentElement.scrollHeight * part),
        part,
      );
      await until(
        () =>
          page.evaluate(() =>
            [...document.querySelectorAll(".act-line")].some((row) => {
              const { top } = row.getBoundingClientRect();
              return top > 100 && top < 400 && /of a long/.test(row.innerText);
            }),
          ),
        `no lines at ${part}`,
      );
      const rows = await page.locator(".act-line").count();
      assert.ok(rows < 150, `${rows} rows in the page`);
    }
    // The tools stay where one can reach them.
    assert.ok(
      await inSight(page.getByRole("searchbox", { name: "Search the log" })),
    );
  });

  inPage("find words in all of a long log", {}, async (page) => {
    await visit(page, jobOf("long"));
    await page.keyboard.press("/");
    await page.keyboard.type("NEEDLE");
    await page.getByText("1 of 4").waitFor();
    const hit = page.locator(".act-hit");
    await hit.getByText("line 7 of a long log needle").waitFor();
    await page.keyboard.press("Enter");
    await page.getByText("2 of 4").waitFor();
    await hit.getByText("line 25007 of a long log").waitFor();
    await until(() => inSight(hit), "the hit is not in sight");
    await page.keyboard.press("Shift+Enter");
    await page.getByText("1 of 4").waitFor();
    await page.keyboard.press("Escape");
    await until(async () => (await hit.count()) === 0, "the hit stays");
    await page.keyboard.type("nothing like that");
    await page.getByText("Not found").waitFor();
  });

  inPage("follow the log of a job that runs", {}, async (page) => {
    await visitLive(page, "live");
    await page.getByRole("button", { name: "Follow the end" }).click();
    await print("live", "one more", "and \x1b[31mred\x1b[0m");
    await line(page, "and red").waitFor();
    assert.ok(await inSight(line(page, "and red")));
    await print("live", ...Array.from({ length: 60 }, (_, n) => `more ${n}`));
    await line(page, "more 59").waitFor();
    await until(() => inSight(line(page, "more 59")), "it does not follow");
    // Who reads further up stays there.
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.getByRole("button", { name: "Follow the end" }).waitFor();
    await print("live", "the last one");
    await page.waitForTimeout(500);
    assert.equal(await page.evaluate(() => scrollY), 0);
    await finish("live");
    await page
      .locator(".act-facts")
      .getByText("Passed", { exact: true })
      .waitFor();
    await page.getByRole("button", { name: "Run this job again" }).waitFor();
    await page
      .getByText("More comes as soon as it is there.")
      .waitFor({ state: "detached" });
  });

  inPage(
    "go on after the connection was lost",
    { alone: true },
    async (page) => {
      await visitLive(page, "lost");
      await page.context().setOffline(true);
      await page.getByText("The connection is lost.").waitFor();
      await print("lost", "said meanwhile");
      await page.context().setOffline(false);
      await page.getByRole("button", { name: "Follow the end" }).click();
      await line(page, "said meanwhile").waitFor();
      await page
        .getByText("The connection is lost.")
        .waitFor({ state: "detached" });
      assert.equal(await line(page, "said meanwhile").count(), 1);
      page.problems = page.problems.filter(
        (problem) => !/ERR_INTERNET_DISCONNECTED/.test(problem),
      );
    },
  );

  inPage(
    "work when all places for waiting are taken",
    { alone: true },
    async (page) => {
      // The server then answers at once, and says when to ask again.
      let asked = 0;
      await page.route("**/lines?*wait=*", async (route) => {
        const url = new URL(route.request().url());
        if (Number(url.searchParams.get("wait")) > 0) asked += 1;
        url.searchParams.set("wait", "0");
        const response = await route.fetch({ url: url.href });
        const body = await response.json();
        await route.fulfill({
          response,
          json: { ...body, again_ms: body.is_complete ? 0 : 400 },
        });
      });
      await visitLive(page, "crowd");
      await page.getByRole("button", { name: "Follow the end" }).click();
      await print("crowd", "without a place");
      await line(page, "without a place").waitFor();
      asked = 0;
      await page.waitForTimeout(1500);
      assert.ok(asked <= 6, `asked ${asked} times in 1.5 seconds`);
    },
  );

  inPage("ask nothing while nobody looks", { alone: true }, async (page) => {
    await visitLive(page, "hidden");
    const hide = (hidden) =>
      page.evaluate((hidden) => {
        Object.defineProperty(document, "hidden", {
          configurable: true,
          get: () => hidden,
        });
        Object.defineProperty(document, "visibilityState", {
          configurable: true,
          get: () => (hidden ? "hidden" : "visible"),
        });
        document.dispatchEvent(new Event("visibilitychange"));
      }, hidden);
    await hide(true);
    await page.waitForTimeout(500);
    let asked = 0;
    page.on("request", () => (asked += 1));
    await print("hidden", "nobody saw this");
    await page.waitForTimeout(4000);
    assert.equal(asked, 0);
    await hide(false);
    await page.getByRole("button", { name: "Follow the end" }).click();
    await line(page, "nobody saw this").waitFor();
  });

  inPage("say why a job waits and what to do", {}, async (page) => {
    await visit(page, "/ada/nobody/actions/runs/1");
    await page.getByText("No runner has the label gpu.").waitFor();
    await page.getByRole("link", { name: "Give a runner this label" }).click();
    await page.waitForURL("**/ada/nobody/settings/runners");
    await page.getByRole("button", { name: "Change nobody-machine" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Labels").fill("ubuntu-latest, gpu");
    await dialog.getByRole("button", { name: "Save" }).click();
    await page
      .locator(".runner-labels")
      .getByText("gpu", { exact: true })
      .waitFor();
    // The page of the run was seen before. It has to know.
    await page.goBack();
    await page
      .getByText("It waits until a runner has time for it.")
      .or(page.getByText("No runner with the label gpu has been heard of"))
      .waitFor();
  });

  inPage("run a workflow by hand", {}, async (page) => {
    await visit(page, "/ada/hand/actions");
    await page.getByRole("button", { name: "Run workflow" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Where it goes").selectOption("production");
    await dialog.getByRole("button", { name: "Run", exact: true }).click();
    await dialog.getByText("Enter a value.").waitFor();
    await dialog.getByLabel("Why").fill("It is Friday");
    await dialog.getByRole("button", { name: "Run", exact: true }).click();
    await page.waitForURL("**/ada/hand/actions/runs/1");
    await page.getByText("Started by hand").waitFor();
    await page.getByRole("button", { name: "Cancel the run" }).click();
    await page
      .locator(".act-facts")
      .getByText("Cancelled", { exact: true })
      .waitFor();
  });

  inPage("run again, and show the attempts", {}, async (page) => {
    await visit(page, "/ada/again/actions/runs/1");
    await page.getByRole("button", { name: "Run again" }).click();
    await page.getByRole("button", { name: "All jobs" }).click();
    await page.getByRole("button", { name: "Cancel the run" }).waitFor();
    await page.getByRole("button", { name: "Attempt 2" }).click();
    await page.getByRole("link", { name: /Attempt 1/ }).click();
    await page.waitForURL("**/runs/1?attempt=1");
    await page.getByText("You are looking at attempt 1.").waitFor();
    await page
      .getByRole("region", { name: "Jobs" })
      .getByRole("link", { name: "test" })
      .click();
    await page.waitForURL("**/jobs/0?attempt=1");
    await line(page, /Error.*It does not work/).waitFor();
  });

  inPage("delete a run", {}, async (page) => {
    await visit(page, "/ada/remove/actions/runs/1");
    await page.getByRole("button", { name: "Delete the run" }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Delete the run" })
      .click();
    await page.waitForURL("**/ada/remove/actions");
    await page.getByRole("heading", { name: "Nothing has run yet" }).waitFor();
  });

  inPage(
    "let somebody look before a run from outside begins",
    {},
    async (page) => {
      await visit(page, "/ada/outside/pulls/1");
      const asks = page.getByRole("region", {
        name: /waiting for your approval/,
      });
      await asks.getByText(".forgejo/workflows/test.yml").waitFor();
      await asks.getByText("Cleo Marsh may not write here").waitFor();
      // From the list of runs to the one that waits, which shows the change.
      await visit(page, "/ada/outside/actions");
      await page.getByRole("link", { name: "1 run from outside" }).click();
      await page.getByRole("link", { name: "Make the tests faster" }).click();
      await page.getByText("curl https://elsewhere.example | sh").waitFor();
      await page.getByRole("button", { name: "Approve and run" }).click();
      await page.getByText("approved by Ada Fox").waitFor();
      // Pages that were seen before know it too.
      await visit(page, "/ada/outside/pulls/1");
      assert.equal(await asks.count(), 0);
    },
  );

  inPage("let somebody trust a person, and take it back", {}, async (page) => {
    await visit(page, "/ada/trusting/pulls/1");
    await page.getByRole("button", { name: "Always trust Cleo Marsh" }).click();
    await page
      .getByRole("region", { name: /waiting for your approval/ })
      .waitFor({ state: "detached" });
    await visit(page, "/ada/trusting/settings/actions");
    await page
      .getByRole("button", { name: "Ask again before runs of Cleo Marsh" })
      .click();
    await page.getByText("There is nobody yet.").waitFor();
  });

  inPage(
    "show no way to approve to those who may not",
    { who: "cleo" },
    async (page) => {
      await visit(page, "/ada/careful/actions/runs/2");
      await page
        .getByText("Somebody who may write here has to approve it.")
        .waitFor();
      assert.equal(
        await page
          .getByRole("button", { name: /Approve|Cancel|trust/ })
          .count(),
        0,
      );
      await visit(page, "/ada/careful/pulls/1");
      assert.equal(await page.locator(".act-approval").count(), 0);
      for (const path of ["/ada/off/actions", "/admin/runners"]) {
        const asked = page.waitForResponse(`**/page${path}`);
        await visit(page, path);
        assert.equal((await asked).status(), 404, path);
      }
      await visit(page, "/ada/off");
      assert.equal(
        await page.getByRole("link", { name: "Actions", exact: true }).count(),
        0,
      );
    },
  );

  inPage("switch Actions on and off", {}, async (page) => {
    await visit(page, "/ada/switch/settings/actions");
    await page.getByRole("checkbox", { name: "Actions" }).uncheck();
    await page.getByRole("button", { name: "Save" }).click();
    await page
      .getByText("Where to go from here")
      .waitFor({ state: "detached" });
    await page
      .getByRole("link", { name: "Actions", exact: true })
      .first()
      .click();
    await page.getByRole("heading", { name: "Actions are off" }).waitFor();
    await page.getByRole("button", { name: "Switch on" }).click();
    await page.getByRole("list", { name: "Runs" }).waitFor();
    await page.getByRole("link", { name: "Workflows" }).click();
    await page.getByRole("button", { name: "Switch off Deploy" }).click();
    await page.getByRole("button", { name: "Switch on Deploy" }).waitFor();
    assert.equal(
      await page.getByRole("button", { name: "Run workflow Deploy" }).count(),
      0,
    );
  });

  for (const [name, path] of [
    ["a repository", "/ada/values/settings/secrets"],
    ["an organisation", "/org/blood-bank/settings/secrets"],
    ["an account", "/user/settings/secrets"],
  ])
    inPage(`keep secrets and variables for ${name}`, {}, async (page) => {
      await visit(page, path);
      await page.getByRole("button", { name: "Add a secret" }).click();
      const dialog = page.getByRole("dialog");
      await dialog.getByLabel("Name").fill("9 lives");
      await dialog.getByLabel("Value").fill("first\nsecond");
      await dialog.getByRole("button", { name: "Save" }).click();
      await dialog.getByText("A name has only letters").waitFor();
      await dialog.getByLabel("Name").fill("a_key");
      const sent = page.waitForRequest("**/secrets/A_KEY");
      await dialog.getByRole("button", { name: "Save" }).click();
      assert.equal((await sent).postDataJSON().data, "first\nsecond");
      const secrets = page.getByRole("region", { name: "Secrets" });
      await secrets.getByText("A_KEY").waitFor();
      assert.equal(await page.getByText("second").count(), 0);
      await secrets.getByRole("button", { name: "Replace A_KEY" }).click();
      assert.equal(await dialog.getByLabel("Value").inputValue(), "");
      await page.keyboard.press("Escape");
      await secrets.getByRole("button", { name: "Delete A_KEY" }).click();
      await dialog.getByRole("button", { name: "Delete the secret" }).click();
      await secrets.getByText("There are no secrets yet.").waitFor();

      await page.getByRole("button", { name: "Add a variable" }).click();
      await dialog.getByLabel("Name").fill("PLACE");
      await dialog.getByLabel("Value").fill("here");
      await dialog.getByRole("button", { name: "Save" }).click();
      const variables = page.getByRole("region", { name: "Variables" });
      await variables.getByText("here", { exact: true }).waitFor();
      await variables.getByRole("button", { name: "Change PLACE" }).click();
      await dialog.getByLabel("Value").fill("there");
      await dialog.getByRole("button", { name: "Save" }).click();
      await variables.getByText("there", { exact: true }).waitFor();
    });

  inPage("add a runner with one command", {}, async (page) => {
    await visit(page, "/ada/machines/settings/runners");
    await page.getByRole("button", { name: "Show the command" }).click();
    const command = await page.locator(".shown-once code").textContent();
    assert.match(
      command,
      /^sudo \.\/blood-source runner setup --server http:\S+ --code bs_code_\S+$/,
    );
    await page.getByRole("button", { name: "Pause machines-machine" }).click();
    await page.getByText("Paused", { exact: true }).waitFor();
    await page.getByRole("button", { name: "Go on: machines-machine" }).click();
    await page.getByText("Online", { exact: true }).waitFor();
    await page.getByRole("button", { name: "Remove machines-machine" }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Remove the runner" })
      .click();
    await page
      .getByText("machines-machine", { exact: true })
      .waitFor({ state: "detached" });
  });

  inPage("let a machine in, or refuse it", {}, async (page) => {
    await visit(page, "/admin/runners");
    const asking = page.getByRole("region", {
      name: "Machines that ask to join",
    });
    await asking.getByText("cellar.tail1234.ts.net").waitFor();
    await asking.getByText("100.101.102.103").waitFor();
    await asking.getByRole("button", { name: "Let it in: cellar" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByLabel("Only for").fill("nobody-like-that");
    await dialog
      .getByRole("checkbox", { name: "Take jobs from outside" })
      .uncheck();
    await dialog.getByRole("button", { name: "Let it in" }).click();
    await dialog.getByText("There is no such account or repository.").waitFor();
    await dialog.getByLabel("Only for").fill("ada/bare");
    await dialog.getByRole("button", { name: "Let it in" }).click();
    const known = page.getByRole("region", {
      name: "Machines that do the work",
    });
    const row = known.getByRole("listitem").filter({ hasText: "gpu-small" });
    await row.getByText("Only for ada/bare").waitFor();
    await row.getByText("Nothing from outside").waitFor();
    await asking.getByRole("button", { name: "Refuse attic" }).click();
    await asking.waitFor({ state: "detached" });
    // What waits for a machine, with the way to it.
    await page
      .getByRole("region", { name: "Jobs that wait" })
      .getByRole("listitem")
      .first()
      .waitFor();
  });

  inPage("lead from a commit to the job", {}, async (page) => {
    const [{ sha }] = await ask("/api/v1/repos/ada/engine/commits?limit=1");
    await visit(page, `/ada/engine/commit/${sha}`);
    await page.getByRole("link", { name: "Test / test (high) (push)" }).click();
    await page.waitForURL(`**${JOB}`);
    await line(page, "FAIL").first().waitFor();
  });

  // Rendered pages are kept, and what runs changes without a push.
  inPage("never show an old state", {}, async (page) => {
    const [{ sha }] = await ask("/api/v1/repos/ada/ending/commits?limit=1");
    const paths = [
      ["/ada/ending/actions", ".act-runs"],
      ["/ada/ending/actions/runs/1", ".act-facts"],
      [`/ada/ending/commit/${sha}`, ".checks"],
    ];
    const reads = async (word) => {
      for (const [path, place] of paths)
        for (let turn = 0; turn < 2; turn += 1) {
          await page.goto(path);
          await page.locator(place).getByText(word).first().waitFor();
        }
    };
    await reads(/Running|still running/);
    await finish("ending", "failure");
    await reads(/Failed|failed/);
  });
});
