// The start page, exploring, accounts, organisations and making something, in a real browser on the
// server of run.py. example_people.py has the people: finn has a full year, gil just came.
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
const NARROW = { width: 320, height: 640 };
const LONG = "the-society-for-the-study-of-old-valves";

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
    // Nothing that somebody wrote may run.
    page.on("dialog", (dialog) => {
      page.problems.push(`dialog: ${dialog.message()}`);
      void dialog.dismiss();
    });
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
async function api(page, who, method, path, data) {
  const answer = await page.request.fetch(path, {
    method,
    data,
    headers: { Authorization: `token ${people[who].token}` },
  });
  return { status: answer.status(), text: await answer.text() };
}

const focusedLabel = (page) =>
  page.evaluate(() => document.activeElement?.getAttribute("aria-label"));

const EVERYWHERE = [
  [undefined, "/"],
  ["finn", "/"],
  ["finn", "/?q=nothing-has-this-name"],
  ["gil", "/"],
  ["finn", "/explore/repos"],
  [undefined, "/explore/repos?sort=name&page=2"],
  [undefined, "/explore/users"],
  [undefined, "/explore/organizations"],
  [undefined, "/licences"],
  ["finn", "/finn"],
  [undefined, "/finn?year=2025"],
  ["gil", "/gil"],
  [undefined, "/finch"],
  [undefined, "/mariam"],
  ["finn", "/lighthouse"],
  [undefined, "/lighthouse"],
  ["finn", `/${LONG}`],
  ["finn", "/repo/create"],
  ["finn", "/lighthouse/lamp/generate"],
  ["gil", "/lighthouse/lamp/generate"],
  [undefined, "/lighthouse/lamp/generate"],
  ["finn", "/org/create"],
  [undefined, "/repo/create"],
  ["finn", "/org/lighthouse/settings"],
  ["finn", "/org/lighthouse/settings/members"],
  ["finn", "/org/lighthouse/settings/teams"],
  ["finn", "/org/lighthouse/settings/teams/new"],
  ["finn", "/org/lighthouse/settings/teams/10"],
  ["bo", "/lighthouse/foghorn"],
  ["finn", "/org/lighthouse/settings/deleted"],
  ["finn", "/org/lighthouse/settings/danger"],
  ["mariam", "/org/lighthouse/settings"],
  ["finn", "/finn/zenith"],
];

describe("licences", () => {
  inPage("shows whose work is in the program", {}, async (page) => {
    await visit(page, "/licences");
    const solid = page.locator("details", { hasText: "solid-js" });
    await solid.locator("summary").click();
    await solid.getByText("Copyright (c) 2016-2025 Ryan Carniato").waitFor();
    for (const name of [
      "Hanken Grotesk 3.013",
      "Commit Mono 1.143",
      "Unicode data in Blood",
    ])
      await page.getByText(name, { exact: true }).waitFor();
    const file = await page.request.get("/licences.txt");
    assert.equal(file.headers()["content-type"], "text/plain; charset=utf-8");
    assert.match(await file.text(), /UNICODE LICENSE V3/);
  });

  inPage(
    "leads there from the shortcuts, and loads it only then",
    {},
    async (page) => {
      const asked = [];
      page.on("request", (request) =>
        asked.push(new URL(request.url()).pathname),
      );
      await visit(page, "/");
      await page.keyboard.press("?");
      await page.getByRole("link", { name: "Open-source licences" }).waitFor();
      assert.ok(!asked.includes("/licences.txt"));
      await page.getByRole("link", { name: "Open-source licences" }).click();
      await page
        .getByRole("heading", { level: 1, name: "Open-source licences" })
        .waitFor();
      await page.getByText(/^SQLite/).waitFor();
    },
  );
});

describe("pages about people", { concurrency: 6 }, () => {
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
          page.on("dialog", (dialog) => {
            page.problems.push(`dialog: ${dialog.message()}`);
            void dialog.dismiss();
          });
          try {
            await visit(page, path);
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

describe("lists", { concurrency: 4 }, () => {
  inPage(
    "searches as one types, in the address, and keeps the focus",
    { who: "finn" },
    async (page) => {
      await visit(page, "/");
      await page.keyboard.press("/");
      await page.keyboard.type("sext");
      await page.waitForURL("**/?q=sext");
      await page.getByRole("link", { name: "finn/sextant" }).waitFor();
      assert.equal(await page.locator(".entries > li").count(), 1);
      assert.equal(
        await page.evaluate(() => document.activeElement.value),
        "sext",
      );
      await page.keyboard.type("zzz");
      await page.getByText("matches").waitFor();
      await page.getByRole("link", { name: "Show all" }).click();
      await page.getByRole("link", { name: "Next" }).waitFor();
      assert.equal(await page.getByRole("searchbox").inputValue(), "");
    },
  );

  inPage(
    "sorts and filters with links, and goes from page to page",
    { who: "finn" },
    async (page) => {
      await visit(page, "/explore/repos");
      await page.getByRole("button", { name: "Sort by: Last push" }).click();
      await page.getByRole("link", { name: "Name", exact: true }).click();
      await page.waitForURL("**/explore/repos?sort=name");
      await page.getByRole("link", { name: "ada/engine" }).waitFor();
      await page.getByRole("link", { name: "Next" }).click();
      await page.waitForURL("**?sort=name&page=2");
      await page.getByRole("button", { name: "Show: All" }).click();
      await page.getByRole("link", { name: "Private", exact: true }).click();
      await page.waitForURL("**?sort=name&show=private");
      await page.getByText("Page 1").waitFor({ state: "detached" });
      const labels = await page.locator(".entries .label").count();
      assert.equal(labels, await page.locator(".entries > li").count());
    },
  );

  inPage("says nothing to strangers of what is private", {}, async (page) => {
    for (const path of ["/", "/finn", "/explore/repos", "/lighthouse"]) {
      await visit(page, path);
      const words = await page.locator("main").textContent();
      assert.ok(
        !/diary|foghorn|Private|ledger/.test(words),
        `${path}: ${words}`,
      );
    }
    await visit(page, `/${LONG}`);
    assert.equal(await page.locator("main h1").textContent(), "Nothing here");
  });
});

describe("heat map", { concurrency: 4 }, () => {
  inPage(
    "is one stop for Tab, and the arrows go by day and week",
    { who: "finn" },
    async (page) => {
      const began = new Date().toISOString().slice(0, 10);
      await visit(page, "/finn");
      const cells = page.getByRole("gridcell");
      assert.ok((await cells.count()) >= 365);
      assert.equal(
        await page.locator("[role=gridcell][tabindex='0']").count(),
        1,
      );
      await page.getByRole("button", { name: /^Period/ }).focus();
      await page.keyboard.press("Tab");
      const dates = async () =>
        page.evaluate(() => document.activeElement.dataset.day);
      const last = await dates();
      // Midnight UTC can fall between the request and pressing Tab.
      const end = new Date().toISOString().slice(0, 10);
      assert.ok(last === began || last === end, `${last} outside ${began}–${end}`);
      await page.keyboard.press("ArrowUp");
      await page.keyboard.press("ArrowLeft");
      const days = (Date.parse(last) - Date.parse(await dates())) / 86_400_000;
      assert.equal(days, 8);
      const label = await focusedLabel(page);
      assert.match(
        label,
        /^\w+day \d+ \w+ \d{4}: (No commits|[\d,]+ commits?)$/,
      );
      const told = await page.locator(".heat-told-words").textContent();
      assert.equal(told, label.replace(/^(.*): (.*)$/, "$2 $1"));
      await page.keyboard.press("Escape");
      assert.equal(await page.locator(".heat-told-words").count(), 0);
      await page.keyboard.press("Home");
      await page.keyboard.press("ArrowLeft");
      assert.equal(
        await dates(),
        await cells
          .first()
          .evaluate(
            (c) =>
              [...c.closest("svg").querySelectorAll("[data-day]")]
                .map((d) => d.dataset.day)
                .sort()[0],
          ),
      );
      await page.keyboard.press("Tab");
      assert.notEqual(
        await page.evaluate(() => document.activeElement.getAttribute("role")),
        "gridcell",
      );
    },
  );

  inPage(
    "shows the repositories of a day, by keyboard and pointer",
    { who: "finn" },
    async (page) => {
      await visit(page, "/finn");
      const day = page.locator("[role=gridcell].flow-5").last();
      const label = await day.getAttribute("aria-label");
      await day.hover();
      await page.locator(".heat-told-words").waitFor();
      await day.click();
      const panel = page.locator(".heat-day");
      await panel.getByRole("link", { name: "finn/logbook" }).waitFor();
      assert.match(await page.evaluate(() => location.hash), /^#day-/);
      const words = await panel.locator("h3").textContent();
      // "Friday 13 November 2026: 31 commits in 3 repositories" has the day and its commits.
      const [date, commits] = label.split(" in ")[0].split(": ");
      assert.ok(
        words.startsWith(date) && words.includes(` ${commits} `),
        `${words} ${label}`,
      );
      await checkAxe(page);
      await page.getByRole("button", { name: "Close this day’s list" }).click();
      await panel.waitFor({ state: "detached" });
      await day.focus();
      await page.keyboard.press("Enter");
      await panel.waitFor();
    },
  );

  inPage("counts for each viewer what they may see", {}, async (page) => {
    await visit(page, "/finn");
    const total = () => page.locator(".heat-head p").textContent();
    const stranger = await total();
    await page.context().addCookies([
      {
        name: "blood_source",
        value: people.finn.cookie.split("=")[1],
        url: address,
      },
    ]);
    await visit(page, "/finn");
    const number = (text) =>
      Number(/^[\d,]+/.exec(text)[0].replaceAll(",", ""));
    assert.ok(number(await total()) > number(stranger));
  });

  inPage("goes to another year, and has it as a table", {}, async (page) => {
    await visit(page, "/finn");
    await page.getByRole("button", { name: /^Period/ }).click();
    const year = String(new Date().getUTCFullYear() - 1);
    await page.getByRole("link", { name: year, exact: true }).click();
    await page.waitForURL(`**/finn?year=${year}`);
    await page.getByText(`commits in ${year}.`).waitFor();
    await page.getByText("Show as a table").click();
    await page.getByRole("rowheader", { name: `December ${year}` }).waitFor();
  });

  inPage(
    "shows the newest days on a phone",
    { size: PHONE, touch: true },
    async (page) => {
      await visit(page, "/finn");
      const right = await page
        .locator("[role=gridcell][tabindex='0']")
        .evaluate((cell) => cell.getBoundingClientRect().right);
      assert.ok(right > 0 && right <= PHONE.width, `${right}`);
    },
  );

  inPage("can be read in forced colours", {}, async (page) => {
    await page.emulateMedia({ forcedColors: "active" });
    await visit(page, "/finn");
    const [cell, inside] = await page.evaluate(() =>
      [".flow-5", ".heat-inside"].map(
        (one) => getComputedStyle(document.querySelector(one)).fill,
      ),
    );
    assert.notEqual(cell, inside);
  });
});

describe("making", { concurrency: 4 }, () => {
  inPage(
    "makes one from a template, with what is chosen",
    { who: "gil" },
    async (page) => {
      await visit(page, "/lighthouse/lamp");
      await page.getByRole("link", { name: "Use this template" }).click();
      await page.waitForURL("**/lighthouse/lamp/generate");
      const make = page.getByRole("button", { name: "Create repository" });
      await page.getByLabel("Name", { exact: true }).fill("lantern-copy");
      await page.getByText("It will be gil/lantern-copy.").waitFor();
      // Gil only reads the template, so what its administrators see is not offered.
      assert.equal(await page.getByText("Webhooks").count(), 0);
      await page.getByLabel("Files").uncheck();
      await make.click();
      await page.getByText("Choose at least one thing to copy.").waitFor();
      await page.getByLabel("Files").check();
      await page.getByLabel("Labels").check();
      await checkAxe(page);
      await make.click();
      await page.waitForURL("**/gil/lantern-copy");
      await page.getByText("Initial commit").first().waitFor();
      const own = "/api/v1/repos/gil/lantern-copy";
      const made = JSON.parse((await api(page, "gil", "GET", own)).text);
      assert.deepEqual([made.private, made.template], [true, false]);
      const labels = await api(page, "gil", "GET", `${own}/labels`);
      assert.deepEqual(
        JSON.parse(labels.text).map((label) => label.name),
        ["bulb"],
      );
      // Now this one is a template too, until somebody says no.
      await visit(page, "/gil/lantern-copy/settings");
      const tick = page.getByLabel("This repository is a template");
      const section = page.locator("form", { has: tick });
      await tick.check();
      await section.getByRole("button", { name: "Save" }).click();
      await page.getByRole("link", { name: "Make one now" }).click();
      await page.getByLabel("Rules for branches and tags").waitFor();
      await visit(page, "/explore/repos?show=templates");
      await page.getByRole("link", { name: "gil/lantern-copy" }).waitFor();
      await visit(page, "/gil/lantern-copy/settings");
      await tick.uncheck();
      await section.getByRole("button", { name: "Save" }).click();
      await page
        .getByRole("link", { name: "Make one now" })
        .waitFor({ state: "detached" });
      const again = JSON.parse((await api(page, "gil", "GET", own)).text);
      assert.equal(again.template, false);
    },
  );
  inPage(
    "makes a repository, says first whether the name can be had, and sees the first push",
    { who: "finn" },
    async (page) => {
      await visit(page, "/repo/create?owner=lighthouse");
      assert.equal(await page.getByLabel("Owner").inputValue(), "lighthouse");
      const name = page.getByLabel("Name", { exact: true });
      await name.fill("LAMP");
      await page.getByText("This name is taken.").waitFor();
      await name.fill("a b");
      await page.getByText("A name can have the letters").waitFor();
      await name.fill("fresnel");
      await page.getByText("It will be lighthouse/fresnel.").waitFor();
      await page.getByText("More options").click();
      await page.getByLabel("SHA-256").check();
      await checkAxe(page);
      await page.getByRole("button", { name: "Create repository" }).click();
      await page.waitForURL("**/lighthouse/fresnel");
      await page.getByText("--object-format=sha256").waitFor();
      const made = JSON.parse(
        (await api(page, "finn", "GET", "/api/v1/repos/lighthouse/fresnel"))
          .text,
      );
      assert.equal(made.private, true);
      assert.equal(made.object_format_name, "sha256");
      // A commit that is made elsewhere shows without a load of the page.
      const put = await api(
        page,
        "finn",
        "POST",
        "/api/v1/repos/lighthouse/fresnel/contents/README.md",
        {
          content: Buffer.from("# Fresnel\n").toString("base64"),
          message: "Begin",
        },
      );
      assert.ok(put.status < 300, put.text);
      await page
        .getByRole("link", { name: "README.md", exact: true })
        .first()
        .waitFor({ timeout: 15_000 });
    },
  );

  inPage(
    "makes an organisation, adds a member by a suggestion, and lets one go",
    { who: "gil" },
    async (page) => {
      await visit(page, "/org/create");
      await page.getByLabel("Name", { exact: true }).fill("harbour");
      await page.getByRole("button", { name: "Create organisation" }).click();
      await page.waitForURL("**/harbour");
      await page.getByRole("link", { name: "Manage" }).click();
      const field = page.getByRole("combobox", { name: "Account name" });
      await field.pressSequentially("mar");
      await page.getByRole("option", { name: /mariam/ }).waitFor();
      await checkAxe(page);
      await page.keyboard.press("ArrowDown");
      await page.keyboard.press("Enter");
      assert.equal(await field.inputValue(), "mariam");
      await page.getByLabel("Writer").check();
      await page.getByRole("button", { name: "Add", exact: true }).click();
      const role = page.getByLabel("Role of mariam");
      await role.waitFor();
      assert.equal(await role.inputValue(), "writer");
      await role.selectOption("reader");
      await page.getByText("mariam is a reader now.").waitFor();
      // The last owner stays, and the field says what is true.
      const own = page.getByLabel("Role of gil");
      await own.selectOption("reader");
      await page.getByText("This is the last owner").waitFor();
      assert.equal(await own.inputValue(), "owner");
      await field.fill("nobody-at-all");
      await page.getByRole("button", { name: "Add", exact: true }).click();
      await page.getByText("Nobody here has this name.").waitFor();
      await page.getByRole("button", { name: "Remove mariam" }).click();
      await page
        .getByRole("dialog")
        .getByRole("button", { name: "Remove", exact: true })
        .click();
      await role.waitFor({ state: "detached" });

      await page.getByRole("link", { name: "Rename or delete" }).click();
      await page.getByLabel("New name").fill("seaport");
      await page.getByRole("button", { name: "Rename" }).click();
      await page.waitForURL("**/org/seaport/settings/danger");
      await page.getByRole("button", { name: "Delete seaport" }).click();
      await page.getByLabel("Type seaport to confirm").fill("seaport");
      await page
        .getByRole("button", { name: "Delete this organisation" })
        .click();
      await page.waitForURL(`${address}/`);
      await page.getByText("You are not in an organisation.").waitFor();
    },
  );

  inPage(
    "a team gives the issues of a repository, and not its code",
    { who: "finn" },
    async (page) => {
      await visit(page, "/org/lighthouse/settings/teams");
      await page.getByRole("link", { name: "New team" }).click();
      await page.getByRole("button", { name: "Create team" }).click();
      await page.getByText("Enter a name.").waitFor();
      const name = page.getByLabel("Name", { exact: true });
      await name.fill("watch");
      await page.getByRole("button", { name: "Create team" }).click();
      await page.getByText("already has a team with this name").waitFor();
      await name.fill("Listeners");
      await page.getByRole("radio", { name: "Issues: Read" }).check();
      await page.getByRole("button", { name: "Create team" }).click();
      await page.getByText("Nobody is in this team.").waitFor();
      await checkAxe(page);

      await page.getByRole("combobox", { name: "Account name" }).fill("gil");
      await page
        .getByRole("button", { name: "Add", exact: true })
        .first()
        .click();
      await page.getByRole("link", { name: "gil", exact: true }).waitFor();
      const repository = page.getByLabel("Name of the repository");
      await repository.fill("no-such-thing");
      await repository.press("Enter");
      await page.getByText("no repository with this name").waitFor();
      const seen = async (path) =>
        (await api(page, "gil", "GET", `/api/v1/repos/lighthouse/${path}`))
          .status;
      assert.equal(await seen("foghorn"), 404);
      await repository.fill("foghorn");
      await repository.press("Enter");
      await page.getByRole("link", { name: "foghorn", exact: true }).waitFor();
      assert.equal(await seen("foghorn/issues"), 200);
      assert.equal(await seen("foghorn/contents"), 404);
      assert.equal(await seen("foghorn/pulls"), 404);

      await page.getByRole("radio", { name: "Code: Read" }).check();
      await page.getByRole("button", { name: "Save" }).click();
      await page.getByText("The team is saved.").waitFor();
      assert.equal(await seen("foghorn/contents"), 200);
      await page.getByRole("button", { name: /Remove foghorn from/ }).click();
      await page.getByText("The team has no repository").waitFor();
      assert.equal(await seen("foghorn"), 404);

      await page.getByRole("button", { name: "Delete this team" }).click();
      await page
        .getByRole("dialog")
        .getByRole("button", { name: "Delete this team" })
        .click();
      await page.waitForURL("**/org/lighthouse/settings/teams");
      await page
        .getByRole("link", { name: "Listeners" })
        .waitFor({ state: "detached" });
      // Who is only in teams stays in the organisation without them.
      const left = await api(
        page,
        "finn",
        "DELETE",
        "/api/v1/orgs/lighthouse/members/gil",
      );
      assert.equal(left.status, 204);
    },
  );

  inPage(
    "whoever only has the issues finds the way to them",
    { who: "bo" },
    async (page) => {
      await visit(page, "/lighthouse/foghorn");
      await page
        .getByText("You can see parts of this repository, but not its code.")
        .waitFor();
      const nav = page.getByRole("navigation", { name: "lighthouse/foghorn" });
      assert.equal(await nav.getByRole("link", { name: /Files/ }).count(), 0);
      await nav.getByRole("link", { name: /Issues/ }).click();
      await page.waitForURL("**/lighthouse/foghorn/issues");
      await page.getByRole("heading", { name: "Issues" }).first().waitFor();
    },
  );

  inPage("brings a deleted repository back", { who: "finn" }, async (page) => {
    await visit(page, "/org/lighthouse/settings/deleted");
    await page.getByRole("button", { name: "Restore gone-dark" }).click();
    const dialog = page.getByRole("dialog");
    const name = dialog.getByLabel("Name");
    assert.equal(await name.inputValue(), "gone-dark");
    await name.fill("lamp");
    await dialog.getByRole("button", { name: "Restore" }).click();
    await dialog.locator(".error").waitFor();
    await name.fill("relit");
    await dialog.getByRole("button", { name: "Restore" }).click();
    await page.waitForURL("**/lighthouse/relit");
  });

  inPage("a member can leave", { who: "cleo" }, async (page) => {
    await visit(page, "/lighthouse");
    await page.getByLabel("Show everybody that I am a member").check();
    await page.getByText("Everybody sees that you are a member.").waitFor();
    await page.getByRole("button", { name: "Leave" }).click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Leave", exact: true })
      .click();
    await page.waitForURL(`${address}/`);
    const now = await api(
      page,
      "finn",
      "GET",
      "/api/v1/orgs/lighthouse/members/cleo",
    );
    assert.equal(now.status, 404);
  });
});
