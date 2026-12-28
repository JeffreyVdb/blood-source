// The pages of webhooks in a real browser, with a receiver that really gets them. hooks.py has what is on
// its server. Tests that change something use a repository of their own, because all run side by side.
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
const { receiver, builds, strange, broken, left } = people.hooks;
const NARROW = { width: 320, height: 640 };
const HERE = "/ada/engine/settings/hooks";
const SCRIPT = "<img src=x onerror=alert(1)><script>alert(2)</script>";
const PLACES = {
  "a repository": HERE,
  "an organisation": "/org/blood-bank/settings/hooks",
  "an account": "/user/settings/hooks",
  "the server": "/admin/hooks",
};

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
      if (dialog.type() !== "beforeunload")
        page.problems.push(`dialog: ${dialog.message()}`);
      // Nothing goes on until somebody answers.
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

const part = (page, name) => page.getByRole("region", { name, exact: true });
const rows = (page, name) => part(page, name).getByRole("listitem");
const own = async (path) => {
  const response = await fetch(`${address}/api/blood-source/v1/${path}`, {
    headers: { Authorization: `token ${people.ada.token}` },
  });
  return response.json();
};
const lastOf = async (hook) =>
  (await own(`repos/ada/engine/hooks/${hook}/deliveries`))[0].uuid;
const errorAt = (page, name) => page.locator(`#${name}-note .error`);

describe("the pages of webhooks", { concurrency: 4 }, () => {
  for (const [name, size] of [
    ["desktop", DESKTOP],
    ["a phone", PHONE],
    ["a small phone", { width: 360, height: 740 }],
    ["a narrow phone", NARROW],
  ])
    inPage(
      `fit and are accessible on ${name}`,
      { size, touch: size !== DESKTOP },
      async (page) => {
        for (const path of [
          HERE,
          `${HERE}/new`,
          `${HERE}/${broken}`,
          `${HERE}/${strange}/deliveries/${await lastOf(strange)}`,
        ]) {
          await visit(page, path);
          for (const summary of await page.locator("main summary").all())
            await summary.click();
          if (path.endsWith("/new"))
            await page.getByRole("radio", { name: "What I pick" }).check();
          await checkWidth(page);
          await checkAxe(page);
        }
      },
    );

  for (const [name, path] of Object.entries(PLACES))
    inPage(`are there for ${name}`, {}, async (page) => {
      await visit(page, path);
      await page
        .getByRole("link", { name: "Webhooks", exact: true })
        .and(page.locator("[aria-current]"))
        .waitFor();
      const row = rows(page, "Who is told what happens").first();
      await row.getByText("Last one arrived").waitFor();
      await row.getByRole("link").click();
      await part(page, "What it sent").getByRole("listitem").first().waitFor();
      await rows(page, "What it sent").first().getByRole("link").click();
      await part(page, "What came back").getByText("Status 200").waitFor();
      // The way back, and the list beside it still says where one is.
      await page
        .locator(".hook-way")
        .getByRole("link", { name: "Webhooks" })
        .click();
      await page.waitForURL(`**${path}`);
      await page.getByRole("link", { name: "Add a webhook" }).click();
      await page.waitForURL(`**${path}/new`);
      await page.getByRole("button", { name: "Add this webhook" }).waitFor();
      await checkAxe(page);
    });

  inPage("are not there for others", { who: "bo" }, async (page) => {
    for (const [path, status] of [
      [HERE, 403],
      [`${HERE}/${builds}`, 403],
      [PLACES["an organisation"], 403],
      [PLACES["the server"], 404],
    ]) {
      const asked = page.waitForResponse(`**/page${path}`);
      await visit(page, path);
      assert.equal((await asked).status(), status, path);
      assert.equal(await page.getByText("Builds").count(), 0);
      assert.equal(await page.locator("main form, main .sheet").count(), 0);
    }
    await visit(page, PLACES["an account"]);
    await page.getByText("There is no webhook here yet.").waitFor();
  });

  inPage("say how the last delivery of each went", {}, async (page) => {
    await visit(page, HERE);
    const row = (text) =>
      rows(page, "Who is told what happens").filter({ hasText: text });
    await row("Builds").getByText("Last one arrived").waitFor();
    await row("Builds")
      .getByText("Sends: Pushes, Merge requests, Comments")
      .waitFor();
    await row("Chat").getByText("Last one failed").waitFor();
    await row("/ok/off").getByText("Switched off").waitFor();
    await row("/ok/off").getByText("Nothing sent yet").waitFor();
  });

  inPage("show what others wrote as text only", {}, async (page) => {
    await visit(page, `${HERE}/${strange}/deliveries/${await lastOf(strange)}`);
    const answer = part(page, "What came back");
    await answer.getByText(`x-strange: ${SCRIPT}`).waitFor();
    assert.ok(
      (await answer.locator("pre").last().textContent()).startsWith(SCRIPT),
    );
    await answer
      .getByText("Only the first 8 KB of an answer are kept.")
      .waitFor();
    assert.equal(
      await page.locator("main img, main script, main iframe").count(),
      0,
    );
    // A long text scrolls in itself, also with keys.
    const sent = part(page, "What was sent").locator("pre").last();
    await sent.focus();
    // On a busy machine Chrome sometimes ends the scrolling of a key before it moved anything,
    // though the page let the key through. The next press scrolls, so press as a person would.
    let scrolled = false;
    for (let press = 0; press < 5 && !scrolled; press++) {
      await page.keyboard.press("PageDown");
      scrolled = await page
        .waitForFunction(() => document.activeElement.scrollTop > 0, null, {
          timeout: 2000,
        })
        .then(
          () => true,
          () => false,
        );
    }
    assert.ok(scrolled, "the text does not scroll with keys");
  });

  inPage("never show a secret", {}, async (page) => {
    await visit(page, `${HERE}/${builds}`);
    await page
      .getByText("There is a secret, and it is not shown again.")
      .waitFor();
    assert.equal(
      await page.getByLabel("Secret", { exact: true }).inputValue(),
      "",
    );
    assert.ok(!(await page.content()).includes("s3cret"));
    await visit(page, `${HERE}/${builds}/deliveries/${await lastOf(builds)}`);
    await part(page, "What was sent")
      .getByText("X-Hub-Signature-256")
      .waitFor();
    assert.ok(!(await page.content()).includes("s3cret"));
  });

  inPage("tell failed from waiting, page by page", {}, async (page) => {
    await visit(page, `${HERE}/${broken}`);
    const sent = (text) => rows(page, "What it sent").filter({ hasText: text });
    await sent("There was no answer in time.").getByText("Failed").waitFor();
    const waits = sent("Will be tried again");
    await waits.getByText("3 tries so far, next one in 2").waitFor();
    assert.equal(await waits.getByRole("button").count(), 0);
    await page.getByRole("link", { name: "Next" }).click();
    await page.waitForURL("**?page=2");
    await page.getByText("Page 2").waitFor();
    await visit(page, `${HERE}/${broken}?page=9`);
    await page.getByText("The list ends before this page.").waitFor();
    await visit(page, `${HERE}/${broken}/deliveries/no-answer`);
    await part(page, "What came back")
      .getByText("There was no answer.", { exact: true })
      .waitFor();
  });

  inPage("say when there is no room for more", {}, async (page) => {
    for (const path of ["", "/new"]) {
      await visit(page, `/ada/full/settings/hooks${path}`);
      await page.getByText("There can be 50 webhooks here").waitFor();
      assert.equal(await page.locator("main a.button").count(), 0);
      assert.equal(await page.locator("main form").count(), 0);
    }
  });

  inPage("only show those of an archived repository", {}, async (page) => {
    await visit(page, "/ada/old/settings/hooks");
    await page.getByText("This repository is archived.").waitFor();
    await page.getByRole("link", { name: "Old", exact: true }).click();
    await page.getByRole("heading", { name: "What it sent" }).waitFor();
    assert.equal(await page.locator("main form, main button").count(), 0);
  });

  inPage(
    "keep their signs in forced colours",
    { alone: true },
    async (page) => {
      await page.emulateMedia({ forcedColors: "active" });
      await visit(page, HERE);
      const failed = page.getByText("Last one failed");
      assert.ok((await failed.locator("svg").boundingBox()).width >= 20);
    },
  );
});

describe("changing webhooks", { concurrency: 4 }, () => {
  inPage("adds one, tries it and sends it again", {}, async (page) => {
    await visit(page, "/ada/pumps/settings/hooks");
    await page.getByText("There is no webhook here yet.").waitFor();
    await page.getByRole("link", { name: "Add a webhook" }).click();
    const add = page.getByRole("button", { name: "Add this webhook" });
    await add.click();
    await errorAt(page, "hook-url").getByText("Enter the address").waitFor();
    const url = page.getByLabel("Address", { exact: true });
    assert.ok(await url.evaluate((e) => e === document.activeElement));

    // An internal address, and what somebody can do about it.
    await url.fill("http://10.0.0.1/hook");
    await add.click();
    await errorAt(page, "hook-url")
      .getByText("10.0.0.1 leads to an internal address")
      .waitFor();
    await page.getByText("Which addresses are refused?").click();
    await page.getByText('allowed_hosts = "ci.example.com').waitFor();
    await checkAxe(page);

    await url.fill(`${receiver}/ok/pumps`);
    await page.getByLabel("Name", { exact: true }).fill("Pumps");
    await page.getByLabel("Branches and tags").fill("[main]");
    await add.click();
    await errorAt(page, "hook-branches").waitFor();
    await page.getByLabel("Branches and tags").fill("main");
    await page.getByRole("radio", { name: "What I pick" }).check();
    await page.getByRole("checkbox", { name: /^Pushes/ }).uncheck();
    await add.click();
    await errorAt(page, "hook-events").getByText("Pick at least one").waitFor();
    // What comes along with something else is ticked with it, and cannot be taken out alone.
    await page.getByRole("checkbox", { name: /^Issues/ }).check();
    const labels = page.getByRole("checkbox", { name: "Labels of issues" });
    assert.ok((await labels.isChecked()) && (await labels.isDisabled()));
    await page.getByLabel("Secret", { exact: true }).fill("only-for-pumps");
    await add.click();
    await page.waitForURL(/\/ada\/pumps\/settings\/hooks\/\d+$/);
    const [hook] = await own("repos/ada/pumps/hooks");
    assert.deepEqual(
      [hook.name, hook.events, hook.branch_filter, hook.has_secret],
      ["Pumps", ["issues"], "main", true],
    );

    // The test really goes out, and the page notices by itself that it arrived.
    await page.getByRole("button", { name: "Send a test" }).click();
    const first = rows(page, "What it sent").first();
    await first.getByText("Arrived", { exact: true }).waitFor();
    await first.getByRole("link").click();
    await part(page, "What came back").getByText('"build":117').waitFor();
    const before = page.url();
    await page.getByRole("button", { name: "Send again" }).click();
    await page.waitForFunction((url) => location.href !== url, before);
    await part(page, "How it went").getByText("Repeats").waitFor();
    await part(page, "How it went")
      .getByText("Arrived", { exact: true })
      .waitFor();
    assert.equal(
      (await own(`repos/ada/pumps/hooks/${hook.id}/deliveries`)).length,
      2,
    );
  });

  for (const [name, size] of [
    ["desktop", DESKTOP],
    ["a narrow phone", NARROW],
  ])
    inPage(
      `asks each service for what it needs on ${name}`,
      { size, touch: size !== DESKTOP },
      async (page) => {
        await visit(page, `${HERE}/new`);
        const kind = page.getByLabel("Who gets it");
        const fields = {
          slack: [],
          telegram: ["Chat", "Thread", "Token"],
          matrix: ["Room", "Token"],
          feishu: ["Secret"],
          packagist: ["Package", "Name of the account", "Token"],
          sourcehut_builds: ["Token", "Manifest", "Who may see the build"],
        };
        const all = new Set(Object.values(fields).flat());
        for (const [value, wanted] of Object.entries(fields)) {
          await kind.selectOption(value);
          for (const label of all)
            assert.equal(
              await page.getByLabel(label, { exact: true }).count(),
              wanted.includes(label) ? 1 : 0,
              `${label} for ${value}`,
            );
          assert.equal(
            await page.getByText("How the request looks").count(),
            0,
          );
          await checkWidth(page);
          await checkAxe(page);
        }
        await page
          .getByText("It is told of pushes, and of nothing else.")
          .waitFor();
        await kind.selectOption("gitea");
        await page.getByText("How the request looks").waitFor();
        await page.getByLabel("Authorization header").waitFor();
        await kind.selectOption("forgejo");
      },
    );

  inPage("tells a chat, and keeps its token", {}, async (page) => {
    await visit(page, "/ada/chats/settings/hooks/new");
    const kind = page.getByLabel("Who gets it");
    const add = page.getByRole("button", { name: "Add this webhook" });
    await kind.selectOption("telegram");
    // The usual address is meant if there is none, but the rest is needed.
    await page.getByLabel("Chat", { exact: true }).fill("news");
    await add.click();
    await errorAt(page, "hook-target")
      .getByText("Enter the number of the chat")
      .waitFor();
    await page.getByLabel("Chat", { exact: true }).fill("-1001234");
    await add.click();
    await errorAt(page, "hook-secret").getByText("Enter the token of the bot").waitFor();
    await page.getByLabel("Token", { exact: true }).fill("12:the-Token_1");
    await page
      .getByLabel("Address", { exact: true })
      .fill(`${receiver}/ok/telegram`);
    await add.click();
    await page.waitForURL(/\/ada\/chats\/settings\/hooks\/\d+$/);
    let [hook] = await own("repos/ada/chats/hooks");
    assert.deepEqual(
      [hook.kind, hook.target, hook.has_secret],
      ["telegram", "-1001234", true],
    );
    await page.getByText("There is one, and it is not shown again.").waitFor();
    assert.equal((await page.content()).includes("the-Token"), false);

    // Something else can be changed without entering the token again.
    await page.getByLabel("Thread", { exact: true }).fill("7");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page.getByText("The webhook is saved.").waitFor();
    [hook] = await own("repos/ada/chats/hooks");
    assert.deepEqual([hook.thread, hook.has_secret], ["7", true]);

    // Another service takes nothing of that along.
    await page.getByLabel("Who gets it").selectOption("slack");
    await page
      .getByLabel("Address", { exact: true })
      .fill(`${receiver}/ok/slack`);
    const saved = page.waitForResponse((r) => r.request().method() === "PATCH");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    assert.equal((await saved).status(), 200);
    [hook] = await own("repos/ada/chats/hooks");
    assert.deepEqual(
      [hook.kind, hook.target, hook.thread, hook.has_secret],
      ["slack", "", "", false],
    );
    await page.getByRole("button", { name: "Send a test" }).click();
    const first = rows(page, "What it sent").first();
    await first.getByText("Arrived", { exact: true }).waitFor();
    await first.getByRole("link").click();
    await part(page, "What was sent").getByText('"text":').waitFor();
  });

  inPage("says why the server switched one off", {}, async (page) => {
    await visit(page, `/ada/left/settings/hooks/${left}`);
    const why = page.getByText(/The server switched this webhook off/);
    await why.waitFor();
    assert.match(await why.textContent(), /Bo Lind|bo/);
    await checkAxe(page);
    await page.getByRole("checkbox", { name: "Switched on" }).check();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await why.waitFor({ state: "detached" });
    const [hook] = await own("repos/ada/left/hooks");
    assert.deepEqual([hook.is_active, hook.maker], [true, "ada"]);
  });

  inPage("changes one and deletes it", {}, async (page) => {
    const list = "/ada/valves/settings/hooks";
    await visit(page, list);
    await page.getByRole("link", { name: "Valves", exact: true }).click();
    const url = page.getByLabel("Address", { exact: true });
    const notice = page.getByText("The address is another one now.");
    await url.fill(`${receiver}/ok/other`);
    await notice.waitFor();
    await page.getByRole("radio", { name: "Everything" }).check();
    await page.getByRole("checkbox", { name: "Switched on" }).uncheck();

    // Whoever leaves with something typed is asked.
    await page
      .locator(".hook-way")
      .getByRole("link", { name: "Webhooks" })
      .click();
    await page.getByRole("dialog").getByRole("button").nth(1).click();

    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page.getByText("The webhook is saved.").waitFor();
    await notice.waitFor({ state: "detached" });
    await page.getByText("This webhook is switched off.").waitFor();
    let [hook] = await own("repos/ada/valves/hooks");
    assert.deepEqual(
      [hook.is_active, hook.has_secret, hook.has_authorization],
      [false, true, false],
    );
    assert.equal(hook.events.length, 10);
    await page
      .getByRole("checkbox", { name: "Send without a secret from now on" })
      .check();
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await page
      .getByText("There is a secret, and it is not shown again.")
      .waitFor({ state: "detached" });
    [hook] = await own("repos/ada/valves/hooks");
    assert.equal(hook.has_secret, false);

    await page.getByRole("button", { name: "Delete the webhook" }).click();
    const asks = page.getByRole("dialog");
    await asks.getByText("Valves").waitFor();
    await checkAxe(page);
    await asks.getByRole("button", { name: "Delete the webhook" }).click();
    await page.waitForURL(`**${list}`);
    await page.getByText("There is no webhook here yet.").waitFor();
    assert.deepEqual(await own("repos/ada/valves/hooks"), []);
  });

  inPage("works with the keyboard alone", {}, async (page) => {
    await visit(page, "/ada/keys/settings/hooks");
    const reach = async (target) => {
      for (
        let n = 0;
        n < 40 && !(await target.evaluate((e) => e === document.activeElement));
        n += 1
      )
        await page.keyboard.press("Tab");
      assert.ok(
        await target.evaluate((e) => e === document.activeElement),
        "Tab does not reach it",
      );
    };
    await reach(page.getByRole("link", { name: "Keys", exact: true }));
    await page.keyboard.press("Enter");
    const test = page.getByRole("button", { name: "Send a test" });
    await test.waitFor();
    await reach(test);
    await page.keyboard.press("Enter");
    await rows(page, "What it sent")
      .first()
      .getByText("Arrived", { exact: true })
      .waitFor();
    assert.ok(await test.evaluate((e) => e === document.activeElement));
    await reach(rows(page, "What it sent").first().getByRole("link"));
    await page.keyboard.press("Enter");
    await page.getByRole("heading", { name: "What came back" }).waitFor();
  });

  inPage("says when a test is not possible", { who: "bo" }, async (page) => {
    // Bo has no repository, so there is nothing to send a push of.
    await visit(page, "/user/settings/hooks/new");
    await page.getByLabel("Address", { exact: true }).fill(`${receiver}/ok/bo`);
    await page.getByRole("button", { name: "Add this webhook" }).click();
    await page.getByRole("button", { name: "Send a test" }).click();
    await page
      .getByRole("alert")
      .getByText("There is no repository here yet")
      .waitFor();
  });
});
