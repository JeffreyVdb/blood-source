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

const runsOf = async (name) =>
  (await ask(`/api/v1/repos/ada/${name}/actions/runs`)).workflow_runs;
/** The numbers of the jobs of the first run, by their names. */
const jobsOf = async (name) => {
  const { jobs } = await ask(
    `/api/blood-source/v1/repos/ada/${name}/actions/runs/1/brief`,
  );
  return Object.fromEntries(jobs.map((job) => [job.name, job.place]));
};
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
    "say nothing of code that could not be fetched ahead",
    { alone: true },
    async (page) => {
      // What a page does when the browser is idle waits here until the connection is gone.
      await page.addInitScript(() => {
        window.held = [];
        window.requestIdleCallback = (run) => window.held.push(run);
        window.cancelIdleCallback = () => {};
      });
      await visitLive(page, "lost");
      await until(() => page.evaluate(() => window.held.length > 0), "idle");
      await page.context().setOffline(true);
      const failed = page.waitForEvent("requestfailed", (request) =>
        request.url().endsWith(".js"),
      );
      await page.evaluate(() => window.held.splice(0).forEach((run) => run()));
      await failed;
      await page.getByText("The connection is lost.").waitFor();
      await page.context().setOffline(false);
      // It is fetched again for whoever needs it.
      await page.keyboard.press("Control+k");
      await page.getByRole("dialog").waitFor();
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
    await page
      .getByRole("link", { name: "Change the labels of a runner" })
      .click();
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
      .or(
        page.getByText(
          "No runner with the label gpu has been heard of in the last 3 minutes",
        ),
      )
      .waitFor();
  });

  inPage(
    "say whom to ask when somebody can only wait",
    { who: "cleo" },
    async (page) => {
      await visit(page, "/ada/nobody/actions/runs/1");
      await page
        .getByText(
          /gpu.*Change “runs-on” in the workflow, or ask an administrator|runner has time|Ask an administrator to start one/,
        )
        .waitFor();
      assert.equal(
        await page.locator("a[href*='/settings/runners']").count(),
        0,
      );
    },
  );

  inPage(
    "send only what the workflow asks for on the chosen branch",
    { alone: true },
    async (page) => {
      let sent = 0;
      await page.route("**/dispatches", (route) => {
        sent += 1;
        return route.abort();
      });
      let letGo;
      await page.route("**/form?ref=other", async (route) => {
        await new Promise((resolve) => (letGo = resolve));
        await route.continue();
      });
      await visit(page, "/ada/hand/actions");
      await page.getByRole("button", { name: "Run workflow" }).click();
      const dialog = page.getByRole("dialog");
      await dialog.getByLabel("Why").fill("It is Friday");
      const branch = dialog.getByLabel("Branch or tag");
      await branch.fill("other");
      // What the first branch asks for is gone at once, and nothing goes out.
      assert.equal(await dialog.getByLabel("Why").count(), 0);
      await branch.press("Enter");
      await until(() => letGo, "nobody asks for the other form");
      await branch.press("Enter");
      assert.equal(sent, 0);
      letGo();
      await dialog.getByLabel("Who asked").waitFor();
      await dialog.getByLabel("Which door").waitFor();
      await branch.press("Enter");
      await dialog.getByText("Enter a value.").waitFor();
      assert.equal(sent, 0);
    },
  );

  inPage("show all of a log whose lines are long", {}, async (page) => {
    const jobs = await jobsOf("odd");
    await page.goto(`/ada/odd/actions/runs/1/jobs/${jobs.test}`);
    // They come 17 at a time, and those further down once somebody scrolls there.
    for (const n of [0, 25])
      await page.locator(".act-line", { hasText: `long ${n} x` }).waitFor();
    await page.evaluate(() =>
      window.scrollTo(0, document.documentElement.scrollHeight),
    );
    await page.locator(".act-line", { hasText: "long 59 x" }).waitFor();
  });

  inPage("say which lines of a log are damaged", {}, async (page) => {
    const jobs = await jobsOf("odd");
    let asked = 0;
    page.on("request", (request) => {
      if (/lines\?from=\d+&limit=/.test(request.url())) asked += 1;
    });
    await visit(page, `/ada/odd/actions/runs/1/jobs/${jobs.lost}`);
    const step = page.getByRole("button", { name: /Look around/ }).last();
    if ((await step.getAttribute("aria-expanded")) === "false")
      await step.click();
    await line(page, "line number 2").waitFor();
    await line(page, "line number 6").waitFor();
    assert.equal(await line(page, "[lines 4 to 6 are damaged]").count(), 3);
    const before = asked;
    await page.setViewportSize({ width: 900, height: 500 });
    await page.setViewportSize(DESKTOP);
    await page.waitForTimeout(300);
    assert.equal(asked, before);
    // The file says the same.
    const text = await page.evaluate(
      async (path) => (await fetch(path)).text(),
      await page
        .getByRole("link", { name: "Download the log" })
        .getAttribute("href"),
    );
    assert.match(
      text,
      /line number 2\n\[lines 4 to 6 are damaged\]\n.*line number 6/,
    );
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
    // What was said about the code then belongs to that attempt too.
    const said = page.getByRole("region", { name: "Annotations" });
    await said.getByText("One test failed").waitFor();
    assert.match(
      await said.getByRole("link", { name: "test" }).getAttribute("href"),
      /\/jobs\/0\?attempt=1$/,
    );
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
      await page.getByRole("link", { name: "1 run", exact: true }).click();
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
    const trust = page.getByRole("button", {
      name: "Always trust Cleo Marsh (cleo)",
    });
    // One key is not enough, and whoever changes their mind is where they were.
    await trust.focus();
    await page.keyboard.press("Enter");
    const dialog = page.getByRole("dialog", {
      name: "Always trust Cleo Marsh (cleo)?",
    });
    await dialog.getByText("runs that change workflows").waitFor();
    await checkAxe(page);
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "detached" });
    await until(
      () => trust.evaluate((button) => button === document.activeElement),
      "the focus is lost",
    );
    await page.keyboard.press("Enter");
    await dialog.getByRole("button", { name: "Trust and run" }).click();
    await page
      .getByRole("region", { name: /waiting for your approval/ })
      .waitFor({ state: "detached" });
    await visit(page, "/ada/trusting/settings/actions");
    await page
      .getByRole("button", { name: "Stop trusting Cleo Marsh" })
      .click();
    await page.getByText("There is nobody yet.").waitFor();
  });

  // What was approved is the commit that somebody looked at.
  inPage(
    "ask again when the change is another one meanwhile",
    {},
    async (page) => {
      for (const [name, path] of [
        ["swift", "/ada/swift/pulls/1"],
        ["swiftly", "/ada/swiftly/actions/runs/2"],
      ]) {
        await visit(page, path);
        await page
          .getByRole("button", { name: "Always trust Cleo Marsh (cleo)" })
          .click();
        const dialog = page.getByRole("dialog", {
          name: "Always trust Cleo Marsh (cleo)?",
        });
        await dialog.waitFor();
        await ask(`/api/v1/repos/cleo/${name}/contents/more.txt`, {
          who: "cleo",
          method: "POST",
          body: { content: "bW9yZQ==", branch: "faster", message: "More" },
        });
        await page
          .getByText("has changed meanwhile, so nothing was approved")
          .first()
          .waitFor({ timeout: 25_000 });
        assert.equal(await dialog.count(), 0);
        const trusted = await ask(
          `/api/blood-source/v1/repos/ada/${name}/actions/trusted`,
        );
        assert.deepEqual(trusted, []);
        for (const run of await runsOf(name))
          if (run.event === "pull_request")
            assert.ok(run.need_approval || run.conclusion === "cancelled");
      }
    },
  );

  inPage("name every file whose change is not shown", {}, async (page) => {
    const others = [];
    page.on("request", (request) => {
      if (/\/diff\?/.test(request.url())) others.push(request.url());
    });
    await visit(page, "/ada/many/actions/runs/2");
    const asks = page.locator(".act-approval");
    await asks.getByText("It changes 126 workflow or action files:").waitFor();
    await asks.getByText("26 more files are not in this list.").waitFor();
    await asks
      .getByText("The changes of 106 files are not on this page.")
      .waitFor();
    const rows = asks.locator(".act-paths li");
    assert.equal(await rows.count(), 100);
    const hidden = rows.filter({ hasText: "there are too many files" });
    assert.equal(await hidden.count(), 80);
    // The rest of the page counts all of them too, and does not ask for files that are not among these.
    await page.getByRole("heading", { name: "126 files changed" }).waitFor();
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    assert.equal(await page.locator(".diff-file").count(), 20);
    assert.equal(await page.getByText("curl https://elsewhere").count(), 0);
    await checkWidth(page);
    await checkAxe(page);
    // The one that runs is the last of the workflows, and its line leads to it.
    await hidden.getByRole("link", { name: "test.yml" }).click();
    await page.waitForURL(
      "**/ada/many/pulls/1/files#.forgejo/workflows/test.yml",
    );
    await page.getByText("curl https://elsewhere.example | sh").waitFor();
    assert.deepEqual(others, []);
  });

  inPage("let several runs begin together, or none", {}, async (page) => {
    // Git knows what this change does. One run for which it does not is enough for the warning.
    await page.route("**/page/ada/both/pulls/1", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      if (data.held) data.held.unknown = true;
      await route.fulfill({ response, json: data });
    });
    const sent = [];
    page.on("request", (request) => {
      if (request.method() === "POST" && /\/actions\//.test(request.url()))
        sent.push([new URL(request.url()).pathname, request.postDataJSON()]);
    });
    await visit(page, "/ada/both/pulls/1");
    const asks = page.locator(".act-approval");
    await asks.getByText("it has your secrets and may write").waitFor();
    await asks.getByText(".forgejo/workflows/test.yml").waitFor();
    await asks.getByText("For at least one of these runs").waitFor();
    await page.getByRole("button", { name: /^Always trust Cleo/ }).click();
    await page.getByRole("button", { name: "Trust and run" }).click();
    await asks.waitFor({ state: "detached" });
    assert.equal(sent.length, 1);
    assert.equal(
      sent[0][0],
      "/api/blood-source/v1/repos/ada/both/actions/approvals",
    );
    assert.deepEqual(
      [sent[0][1].trust, sent[0][1].runs.map(({ number }) => number).sort()],
      [true, [2, 3]],
    );
    const trusted = await ask(
      "/api/blood-source/v1/repos/ada/both/actions/trusted",
    );
    assert.deepEqual(
      trusted.map(({ account }) => account),
      ["cleo"],
    );
  });

  inPage("offer only what the server lets somebody do", {}, async (page) => {
    let decides = true;
    await page.route("**/page/ada/engine/actions**", async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      data.may.decide = decides;
      await route.fulfill({ response, json: data });
    });
    const decided = /^Run again$|^Run this job|^Switch o|^Delete the run$/;
    const pages = ["/ada/engine/actions/workflows", RUN, JOB];
    for (const path of pages) {
      await visit(page, path);
      assert.notEqual(
        await page.getByRole("button", { name: decided }).count(),
        0,
        path,
      );
    }
    decides = false;
    for (const path of pages) {
      await visit(page, path);
      assert.equal(
        await page.getByRole("button", { name: decided }).count(),
        0,
        path,
      );
    }
    // Starting one is another right.
    await visit(page, "/ada/engine/actions/workflows");
    await page.getByRole("button", { name: "Run workflow Deploy" }).waitFor();
  });

  inPage("show names that cannot turn the text around", {}, async (page) => {
    const pages = [
      ["/ada/names/actions", "feat/\ufffdlive"],
      ["/ada/names/actions/workflows", "Work\ufffdflow"],
      ["/ada/names/actions/runs/2", "Jo\ufffdb"],
      ["/ada/names/actions/runs/2/jobs/0", "St\ufffdep"],
    ];
    for (const [path, name] of pages) {
      await visit(page, path);
      await page.getByText(name).filter({ visible: true }).first().waitFor();
      const turning = await page.evaluate(() => {
        const marks = /[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/;
        const found = marks.test(document.title) ? ["title"] : [];
        const all = document.createTreeWalker(
          document.body,
          NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT,
        );
        for (let node = all.nextNode(); node; node = all.nextNode())
          if (node.nodeType === Node.TEXT_NODE) {
            if (marks.test(node.data)) found.push(node.data);
          } else
            for (const { name, value } of node.attributes)
              if (marks.test(value)) found.push(`${name}=${value}`);
        return found;
      });
      assert.deepEqual(turning, [], path);
    }
    // The filter still asks for the branch by its own name.
    await visit(page, "/ada/names/actions");
    await page.getByRole("button", { name: /^Branch/ }).click();
    await page.getByRole("link", { name: "feat/\ufffdlive" }).click();
    await page.waitForURL(/branch=feat%2F%E2%80%AElive/);
    await until(
      async () => (await page.locator(".act-runs > li").count()) === 1,
      "the branch is not found by its name",
    );
  });

  inPage("keep a log fast that wants to fill the page", {}, async (page) => {
    const looks = [];
    page.on("request", (request) => {
      const { searchParams } = new URL(request.url());
      if (/group\]$/.test(searchParams.get("q") ?? ""))
        looks.push(searchParams.get("q"));
    });
    await visit(page, jobOf("dense"));
    await page.getByText("From line 10,003 on, they are not folded").waitFor();
    assert.ok(looks.length <= 40, `${looks.length} requests for groups`);
    await page.getByRole("button", { name: "Look around" }).click();
    const letters = page.locator(".act-line", {
      has: page.getByRole("link", { name: "Line 1", exact: true }),
    });
    const colours = page.locator(".act-line", {
      has: page.getByRole("link", { name: "Line 2", exact: true }),
    });
    await colours.locator(".ansi-red").first().waitFor();
    const nodes = (row) => row.locator(".act-text *").count();
    const text = (row) => row.locator(".act-text").textContent();
    assert.ok((await nodes(colours)) <= 100, `${await nodes(colours)} nodes`);
    assert.equal(await text(colours), "ab".repeat(4000));
    await page.getByRole("searchbox", { name: "Search the log" }).fill("a");
    // Two lines have it, however many marks are left out.
    await page.getByText("1 of 2", { exact: true }).waitFor();
    await letters.locator("mark").first().waitFor();
    assert.ok((await nodes(letters)) <= 100, `${await nodes(letters)} marks`);
    assert.ok((await nodes(colours)) <= 300, `${await nodes(colours)} nodes`);
    assert.equal(await text(colours), "ab".repeat(4000));
    // Whoever copies the line gets all of it.
    const copied = await letters.locator(".act-text").evaluate((line) => {
      getSelection().selectAllChildren(line);
      return getSelection().toString();
    });
    assert.equal(copied, "a".repeat(60_000));
  });

  inPage("warn of a run that has secrets", {}, async (page) => {
    const [run] = await runsOf("target");
    await visit(page, `/ada/target/actions/runs/${run.run_number}`);
    await page.getByText("Merge request, base workflow").waitFor();
    await page.getByText("it has your secrets and may write").waitFor();
    assert.equal(await page.getByText("none of your secrets").count(), 0);
    await visit(page, "/ada/target/pulls/1");
    await page.getByText("it has your secrets and may write").waitFor();
    // The other kind says the opposite.
    await visit(page, "/ada/careful/actions/runs/2");
    await page.getByText("It gets none of your secrets.").waitFor();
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
      // No browser keeps it.
      assert.equal(
        await dialog.getByLabel("Value").getAttribute("autocomplete"),
        "off",
      );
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
      // Logs cannot hide a value that is too short. That stays on the page until there is a longer one.
      await page.getByRole("button", { name: "Add a secret" }).click();
      await dialog.getByLabel("Name").fill("SHORT");
      await dialog.getByLabel("Value").fill("ab");
      await dialog.getByRole("button", { name: "Save" }).click();
      const warning = secrets.getByText("Logs can’t hide SHORT");
      await warning.waitFor();
      await secrets.getByRole("button", { name: "Replace SHORT" }).click();
      await dialog.getByLabel("Value").fill("long enough");
      await dialog.getByRole("button", { name: "Save" }).click();
      await warning.waitFor({ state: "detached" });
      await secrets.getByRole("button", { name: "Delete SHORT" }).click();
      await dialog.getByRole("button", { name: "Delete the secret" }).click();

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
      /^sudo blood-source runner setup --server http:\S+ --code bs_code_\S+$/,
    );
    // The machines of the server are in the same list, and one of them is paused.
    const row = page
      .getByRole("listitem")
      .filter({ has: page.getByText("machines-machine", { exact: true }) });
    await row.getByRole("button", { name: "Pause machines-machine" }).click();
    await row.getByText("Paused", { exact: true }).waitFor();
    await row.getByRole("button", { name: "Resume machines-machine" }).click();
    await row.getByText("Online", { exact: true }).waitFor();
    await page.getByRole("button", { name: "Remove machines-machine" }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Remove the runner" })
      .click();
    await page
      .getByText("machines-machine", { exact: true })
      .waitFor({ state: "detached" });
  });

  inPage(
    "build the runner setup command with resource and advanced options",
    {},
    async (page) => {
      await visit(page, "/ada/engine/settings/runners");
      await page.getByRole("button", { name: "Show the command" }).click();
      const commandBox = page.locator(".shown-once code");
      const initial = (await commandBox.textContent()).trim();
      assert.match(
        initial,
        /^sudo blood-source runner setup --server http:\S+ --code bs_code_\S+$/,
      );
      const code = initial.match(/bs_code_\S+/)[0];

      await page.getByRole("radio", { name: /The whole machine/ }).check();
      await until(
        async () =>
          ((await commandBox.textContent()) ?? "").includes(
            "--memory all --cpus all",
          ),
        "whole machine flags are missing from the command",
      );
      assert.ok(
        (await commandBox.textContent()).includes(`--code ${code}`),
        "the join code changed when switching to the whole machine",
      );

      await page.getByLabel("Jobs at once").fill("6");
      await until(
        async () => ((await commandBox.textContent()) ?? "").includes("--jobs 6"),
        "jobs flag is missing from the command",
      );

      await page.getByRole("radio", { name: /Custom limits/ }).check();
      await page.getByLabel("Memory", { exact: true }).fill("16g");
      await page.getByLabel("Processors", { exact: true }).fill("4");
      await until(
        async () =>
          ((await commandBox.textContent()) ?? "").includes(
            "--memory 16g --cpus 4 --jobs 6",
          ),
        "custom resource limits are missing from the command",
      );
      assert.ok(
        (await commandBox.textContent()).includes(`--code ${code}`),
        "the join code changed when switching to custom limits",
      );

      await page.locator("summary", { hasText: "Advanced options" }).click();
      const dataDir = page.getByLabel("Data directory");
      const disk = page.getByLabel("Disk size for jobs");
      const name = page.getByLabel("Runner name");
      const refuse = page.getByLabel("Extra blocked networks");
      const caFile = page.getByLabel("CA certificate file");
      const noAsk = page.getByLabel("Do not ask before making changes");
      for (const field of [dataDir, disk, name, refuse, caFile, noAsk])
        await field.waitFor({ state: "visible" });
      await checkWidth(page);
      await checkAxe(page);

      await dataDir.fill("/data/blood-source-runner");
      await disk.fill("120g");
      await name.fill("Build box 1");
      await refuse.fill("203.0.113.0/24, 198.51.100.1");
      await caFile.fill("/etc/ssl/certs/local ca.pem");
      await noAsk.check();
      await until(async () => {
        const text = (await commandBox.textContent()) ?? "";
        return [
          "--name 'Build box 1'",
          "--disk 120g",
          "--data-dir /data/blood-source-runner",
          "--refuse 203.0.113.0/24 --refuse 198.51.100.1",
          "--ca-file '/etc/ssl/certs/local ca.pem'",
          "--yes",
          `--code ${code}`,
        ].every((part) => text.includes(part));
      }, "advanced options are missing from the command");

      await dataDir.fill("/etc/runner");
      await page
        .getByText(
          "Enter an absolute path such as /data/blood-source-runner, outside system directories like /etc or /home.",
        )
        .waitFor();
      await commandBox.waitFor({ state: "hidden" });
      await page
        .getByText("Fix the highlighted options before copying the command.")
        .waitFor();

      await dataDir.fill("/data/blood-source-runner");
      await commandBox.waitFor({ state: "visible" });
      await page
        .getByText("Fix the highlighted options before copying the command.")
        .waitFor({ state: "detached" });
      const recovered = (await commandBox.textContent()) ?? "";
      assert.ok(
        recovered.includes(`--code ${code}`),
        "the join code changed after fixing data directory",
      );
      assert.ok(
        recovered.includes("--data-dir /data/blood-source-runner"),
        "data directory flag is missing after recovery",
      );
      assert.ok(
        recovered.includes("--ca-file '/etc/ssl/certs/local ca.pem'"),
        "ca-file flag is missing after recovery",
      );
    },
  );

  inPage(
    "show machine update command in change runner dialog",
    {},
    async (page) => {
      await visit(page, "/ada/engine/settings/runners");
      const row = page
        .getByRole("listitem")
        .filter({ has: page.getByText("engine-machine", { exact: true }) });
      await row.getByRole("button", { name: "Change engine-machine" }).click();
      const dialog = page.getByRole("dialog");
      await dialog.getByText("Resources on the machine").click();
      await dialog.getByRole("radio", { name: /The whole machine/ }).check();
      await dialog.getByLabel("Jobs at once").fill("8");
      const pre = dialog.locator("pre");
      await until(
        async () =>
          ((await pre.textContent()) ?? "").trim() ===
          "sudo blood-source runner setup --memory all --cpus all --jobs 8",
        "the update command did not reflect the chosen machine limits",
      );

      // Invalid machine options hide the update command without blocking server-side saves.
      await dialog.getByLabel("Jobs at once").fill("99");
      await pre.waitFor({ state: "hidden" });
      await dialog.getByText("Enter a whole number from 1 to 64.").waitFor();
      await dialog
        .getByText("Fix the highlighted options before copying the command.")
        .waitFor();

      const labels = dialog.getByLabel("Labels");
      const original = await labels.inputValue();
      await labels.fill(original ? `${original}, fast` : "fast");
      await dialog.getByRole("button", { name: "Save" }).click();
      await row.locator(".runner-labels").getByText("fast", { exact: true }).waitFor();

      await row.getByRole("button", { name: "Change engine-machine" }).click();
      await dialog.getByLabel("Labels").fill(original);
      await dialog.getByRole("button", { name: "Save" }).click();
      await row
        .locator(".runner-labels")
        .getByText("fast", { exact: true })
        .waitFor({ state: "detached" });
    },
  );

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

  inPage(
    "go on at a job that is over while its run is not",
    {},
    async (page) => {
      await visit(page, jobOf("pair"));
      const later = page
        .getByRole("navigation", { name: "Jobs" })
        .getByRole("link", { name: "later" });
      await later.getByText("Running").waitFor();
      const again = page.getByRole("button", { name: /^Run this job/ });
      assert.equal(await again.count(), 0);
      await finish("pair");
      await again.waitFor();
      await later.getByText("Passed").waitFor();
    },
  );

  inPage("wait for all checks of a commit", {}, async (page) => {
    const [{ sha }] = await ask("/api/v1/repos/ada/bare/commits?limit=1");
    const say = (context, state) =>
      ask(`/api/v1/repos/ada/bare/statuses/${sha}`, {
        method: "POST",
        body: { context, state },
      });
    await say("lint", "failure");
    await say("build", "pending");
    await visit(page, `/ada/bare/commit/${sha}?w=1`);
    const build = page.locator(".checks li", { hasText: "build" });
    const before = await build.innerText();
    await say("build", "success");
    await until(
      async () => (await build.innerText()) !== before,
      "the page never asks again",
    );
  });

  inPage("keep the place in a list whose rows go", {}, async (page) => {
    const start = async () => {
      const { run_number } = await ask(
        "/api/v1/repos/ada/leaving/actions/workflows/deploy.yml/dispatches",
        {
          method: "POST",
          body: {
            ref: "main",
            inputs: { reason: "x" },
            return_run_info: true,
          },
        },
      );
      return run_number;
    };
    const stop = async (number) => {
      const run = (await runsOf("leaving")).find(
        ({ run_number }) => run_number === number,
      );
      await ask(`/api/v1/repos/ada/leaving/actions/runs/${run.id}/cancel`, {
        method: "POST",
      });
    };
    const [first, last] = [await start(), await start()];
    await visit(page, "/ada/leaving/actions?state=waiting");
    const has = (selector) => () =>
      page.evaluate(
        (wanted) => document.activeElement?.matches(wanted) ?? false,
        selector,
      );
    await page.locator(`.act-runs a[href$="/runs/${last}"]`).focus();
    await stop(last);
    await until(
      has(`.act-runs a[href$="/runs/${first}"]`),
      "the next row has not got the focus",
    );
    await stop(first);
    await until(has(".act-filters *"), "the filters have not got the focus");
  });

  // Rendered pages are kept, and what runs changes without a push.
  inPage("never show an old state", {}, async (page) => {
    const [{ sha }] = await ask("/api/v1/repos/ada/ending/commits?limit=1");
    const paths = [
      ["/ada/ending/actions", ".act-runs"],
      ["/ada/ending/actions/runs/1", ".act-facts"],
      [jobOf("ending"), ".act-facts"],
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
    // Without loading the page anew: from the list to the run, and back once it is over.
    await page.goto("/ada/ending/actions");
    await page
      .getByRole("list", { name: "Runs" })
      .getByText("Running", { exact: true })
      .first()
      .waitFor();
    await page.locator(".act-runs a").first().click();
    await page.waitForURL("**/actions/runs/1");
    await finish("ending", "failure");
    // Whoever cannot see it hears it.
    await page.getByRole("status").getByText("Failed").waitFor();
    await page
      .getByRole("navigation", { name: /./ })
      .getByRole("link", { name: "Actions", exact: true })
      .first()
      .click();
    await page.waitForURL("**/ada/ending/actions");
    const list = page.getByRole("list", { name: "Runs" });
    await list.getByText("Failed", { exact: true }).first().waitFor();
    assert.equal(await list.getByText("Running", { exact: true }).count(), 0);
    await reads(/Failed|failed/);
  });
});
