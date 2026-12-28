// Files in Git LFS in a real browser: where files are shown, in the settings, and on the page that makes
// a repository. large.py has what is in them.
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { writeFile } from "node:fs/promises";
import { after, before, describe, it } from "node:test";
import { axeSource, launch, openTab, PHONE, visit } from "./browser.mjs";

const { address, people, slow } = JSON.parse(process.env.EXAMPLE);
const GALLERY = "/ada/gallery";
const NARROW = { width: 320, height: 640 };

let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

function inPage(name, options, run) {
  it(name, { timeout: 60_000 }, async () => {
    const { who, ...rest } = options;
    const cookie = people[who]?.cookie;
    const page = await openTab(browser, { address, cookie, ...rest });
    page.on("dialog", (dialog) => {
      if (dialog.type() !== "beforeunload")
        page.problems.push(`dialog: ${dialog.message()}`);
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

const button = (page, name) => page.getByRole("button", { name, exact: true });
const part = (page, name) => page.getByRole("region", { name, exact: true });
const box = (page, name) => page.getByRole("checkbox", { name, exact: true });
const says = (page, words) => page.getByText(words).first().waitFor();
async function until(what, is) {
  for (let left = 100; ; left -= 1) {
    const now = await what();
    if (is(now)) return now;
    assert.ok(left > 0, `still ${JSON.stringify(now)}`);
    await new Promise((done) => setTimeout(done, 100));
  }
}
const isDrawn = (img, width) =>
  until(
    () => img.evaluate((it) => it.naturalWidth),
    (now) => (width ? now === width : now > 0),
  );
async function get(path) {
  const answer = await fetch(address + path, {
    headers: { Authorization: `token ${people.ada.token}` },
  });
  return { status: answer.status, text: await answer.text() };
}
const json = async (path) =>
  JSON.parse((await get(`/api/blood-source/v1/repos${path}`)).text);

describe("pages with large files", { concurrency: 4 }, () => {
  const all = [
    ["ada", GALLERY],
    [undefined, `${GALLERY}/src/branch/main/drawings`],
    [undefined, `${GALLERY}/src/branch/main/shots`],
    ["ada", `${GALLERY}/src/branch/main/drawings/circuit.png`],
    ["ada", `${GALLERY}/src/branch/main/drawings/lost.png`],
    [undefined, `${GALLERY}/src/branch/main/trace.log`],
    ["ada", `${GALLERY}/settings/large-files`],
    ["ada", "/ada/setup/settings/large-files"],
    ["ada", "/ada/nothing/settings/large-files"],
    ["bo", "/ada/guarded/settings/large-files"],
    ["ada", "/repo/create"],
  ];
  for (const [who, path] of all)
    inPage(`${path} for ${who ?? "a stranger"}`, { who }, async (page) => {
      const answer = await visit(page, path);
      assert.equal(answer.status(), 200);
      await checkAxe(page);
      for (const size of [PHONE, NARROW]) {
        await page.setViewportSize(size);
        // It is wider for a moment, until it has taken the new size.
        await until(
          () =>
            page.evaluate(
              () => document.documentElement.scrollWidth - innerWidth,
            ),
          (wide) => wide <= 0,
        );
      }
    });
});

describe("reading", { concurrency: 4 }, () => {
  inPage("a picture is shown, and not its pointer", {}, async (page) => {
    await visit(page, `${GALLERY}/src/branch/main/drawings/circuit.png`);
    await isDrawn(page.locator("figure.picture img"), 640);
    await says(page, "Large file");
    assert.equal(await page.getByText("oid sha256").count(), 0);
    assert.equal(await page.getByRole("link", { name: "Blame" }).count(), 0);
    const raw = page.getByRole("link", { name: "Raw", exact: true });
    assert.match(await raw.getAttribute("href"), /\/media\/branch\/main\//);
  });

  inPage("a text has its lines", {}, async (page) => {
    await visit(page, `${GALLERY}/src/branch/main/trace.log`);
    await says(page, "400 lines");
    await says(page, "valve 7 opened");
  });

  inPage("one that never came is said to be missing", {}, async (page) => {
    await visit(page, `${GALLERY}/src/branch/main/drawings/lost.png`);
    await says(page, "The file itself is not on this server.");
    await visit(page, `${GALLERY}/src/branch/main/drawings`);
    const row = (name) => page.getByRole("row").filter({ hasText: name });
    await row("lost.png").getByText("not on this server").waitFor();
    await row("circuit.png").getByText("KB").waitFor();
  });

  inPage(
    "names have room on a phone",
    { size: PHONE, touch: true },
    async (page) => {
      await visit(page, `${GALLERY}/src/branch/main/drawings`);
      const cut = await page
        .getByRole("link", { name: "circuit.png" })
        .evaluate((it) => it.scrollWidth - it.clientWidth);
      assert.ok(cut <= 0, `${cut} pixels are cut off`);
    },
  );

  inPage("a README has its pictures", {}, async (page) => {
    await visit(page, `${GALLERY}?patient=1`);
    const picture = page.getByRole("img", { name: "The large circuit" });
    await isDrawn(picture, 640);
    assert.equal(await picture.getAttribute("width"), "640");
    await page
      .getByRole("link", { name: "Nobody uploaded this one" })
      .waitFor();
  });

  inPage("a grid of pictures gets small ones", {}, async (page) => {
    await visit(page, `${GALLERY}/src/branch/main/shots?display=pictures`);
    const first = page.locator(".pictures img").first();
    await isDrawn(first);
    assert.match(
      await first.getAttribute("src"),
      /\/media\/.*\/shots\/.*\?preview=320$/,
    );
  });

  inPage(
    "a change of a picture shows both, and the pointer on request",
    {},
    async (page) => {
      const commits = await get(`/api/v1/repos${GALLERY}/commits?limit=1`);
      const [{ sha: commit }] = JSON.parse(commits.text);
      await visit(page, `${GALLERY}/commit/${commit}`);
      const file = page
        .locator(".diff-file")
        .filter({ hasText: "circuit.png" });
      await until(
        () =>
          file
            .locator("img")
            .evaluateAll((all) => all.map((it) => it.naturalWidth).join()),
        (sizes) => sizes === "480,640",
      );
      await file.getByRole("button", { name: "Show the pointer" }).click();
      await file.getByText("oid sha256").first().waitFor();
    },
  );
});

describe("the setup", { concurrency: 4 }, () => {
  inPage(
    "is one commit, and says what is there already",
    { who: "ada" },
    async (page) => {
      await visit(page, "/ada/setup/settings/large-files");
      const setup = part(page, "Keep large files out of clones");
      await setup.getByText("1 file is in ordinary commits").waitFor();
      await button(setup, "Set up").click();
      await says(setup, "Choose a kind of files, enter a pattern");
      await box(setup, /^Images/).check();
      await box(setup, /^Leave the files out/).check();
      await setup.getByLabel("Other files").fill("*.step  maps/**");
      await button(setup, "Set up").click();
      await setup
        .getByRole("link", { name: "main is set up for large files." })
        .waitFor();
      assert.ok(await box(setup, /^Images/).isDisabled());
      await says(setup, "Clones leave these files out");
      await says(setup, "Also in Git LFS: *.step, maps/**.");
      const attributes = await get("/ada/setup/raw/branch/main/.gitattributes");
      assert.match(attributes.text, /^\*\.png filter=lfs/m);
      assert.match(attributes.text, /^maps\/\*\* filter=lfs/m);
      const config = await get("/ada/setup/raw/branch/main/.lfsconfig");
      assert.match(config.text, /fetchexclude = \*/);
      await setup.getByLabel("Other files").fill("$(rm)");
      await button(setup, "Set up").click();
      await says(setup, "A pattern has at most 100");
      page.problems = page.problems.filter((it) => !/422/.test(it));
      await checkAxe(page);
    },
  );

  inPage(
    "is a merge request where nobody may push",
    { who: "bo" },
    async (page) => {
      await visit(page, "/ada/guarded/settings/large-files");
      await says(page, "You cannot push to main");
      await box(page, /^Video/).check();
      await button(page, "Set up").click();
      await page
        .getByRole("link", { name: "Merge request #1 sets it up." })
        .click();
      await page.waitForURL(/\/pulls\/1$/);
      await says(page, "Keep large files in Git LFS");
      assert.equal(
        (await get("/ada/guarded/raw/branch/main/.gitattributes")).status,
        404,
      );
    },
  );

  inPage(
    "begins an empty repository, also while one is made",
    { who: "ada" },
    async (page) => {
      await visit(page, "/ada/nothing/settings/large-files");
      await says(page, "This will be its first commit, on main.");
      await visit(page, "/repo/create");
      await page.getByLabel("Name", { exact: true }).fill("pictures");
      assert.equal(await box(page, "Images").count(), 0);
      await box(page, /^Keep images and other large files/).check();
      for (const kind of ["Images", "Design files", "Video", "Audio"])
        await box(page, kind).uncheck();
      await button(page, "Create repository").click();
      await says(page, "Choose a kind of files, enter a pattern");
      await box(page, "Audio").check();
      await checkAxe(page);
      await button(page, "Create repository").click();
      await page.waitForURL(`${address}/ada/pictures`);
      const attributes = await get(
        "/ada/pictures/raw/branch/main/.gitattributes",
      );
      assert.match(attributes.text, /^\*\.wav filter=lfs/m);
      assert.doesNotMatch(attributes.text, /png/);
    },
  );
});

describe("the settings", { concurrency: 4 }, () => {
  inPage("turn Git LFS off, and set a limit", { who: "ada" }, async (page) => {
    await visit(page, "/ada/rules/settings/large-files");
    const rules = part(page, "What may come in");
    const limit = rules.getByLabel("Largest file in an ordinary commit");
    await limit.fill("much");
    await button(rules, "Save").click();
    await says(rules, "Enter a number, such as 5.");
    await limit.fill("0.01");
    await button(rules, "Save").click();
    await says(rules, "The limit has to be at least");
    page.problems = page.problems.filter((it) => !/422/.test(it));
    await limit.fill("2,5");
    await box(rules, /^Take new files/).uncheck();
    await button(rules, "Save").click();
    await says(page, "The rules for large files are saved.");
    const now = await json("/ada/rules/large-files");
    assert.deepEqual([now.on, now.most_in_commit], [false, 2_500_000]);
    await limit.fill("");
    await button(rules, "Save").click();
    await until(
      async () => (await json("/ada/rules/large-files")).most_in_commit,
      (most) => most === null,
    );
  });

  inPage("look through all of history", { who: "ada" }, async (page) => {
    await visit(page, "/ada/rules/settings/large-files");
    const history = part(page, "Largest files in history");
    await button(history, "Look now").click();
    // Also the one that was deleted, whatever its name says.
    await history
      .getByText("raw/<b>photo</b>.psd", { exact: true })
      .waitFor({ timeout: 20_000 });
    await button(history, "Look again").waitFor();
    await history.getByText("Take files out of history").click();
    await says(history, "git lfs migrate import --everything");
    await history.getByText("--include='*.psd'").waitFor();
    await checkAxe(page);
  });

  inPage(
    "remove unused files and locks after asking",
    { who: "ada" },
    async (page) => {
      await visit(page, `${GALLERY}/settings/large-files`);
      const files = part(page, "Files in Git LFS");
      await says(files, "19 files");
      assert.equal(await files.getByRole("listitem").count(), 10);
      await button(files, "Show all 19").click();
      assert.equal(await files.getByRole("listitem").count(), 19);
      await button(files, "Remove unused files").click();
      const dialog = page.getByRole("dialog");
      await checkAxe(page);
      // Finish the removal while the first refresh is finding paths in Git.
      const refresh = page.waitForResponse(
        `**/page${GALLERY}/settings/large-files`,
      );
      await writeFile(slow, "");
      await button(dialog, "Remove unused files").click();
      await until(() => existsSync(`${slow}.reading`), Boolean);
      try {
        const done = await until(
          () => json(`${GALLERY}/large-files`),
          (now) => now.removal && !now.removal.looking,
        );
        assert.deepEqual(
          [done.count, done.unused, done.removal.count],
          [18, 0, 1],
        );
      } finally {
        await writeFile(`${slow}.page`, "go\n");
      }
      const { large_files: first } = await (await refresh).json();
      assert.deepEqual(
        [first.count, first.files.length, first.unused],
        [19, 19, 1],
      );
      assert.deepEqual([first.removal.looking, first.removal.count], [true, 0]);
      // The server searches first, and the page says what went without a visit.
      await says(files, "1 unused file was removed");
      await says(files, "18 files");
      assert.equal(await files.getByRole("listitem").count(), 18);
      assert.equal(await button(files, "Remove unused files").count(), 0);

      const locks = part(page, "Locked files");
      assert.equal(await locks.getByRole("listitem").count(), 2);
      await button(locks, "Remove the lock of pump.mp4").click();
      await button(dialog, "Remove the lock").click();
      await until(
        () => locks.getByRole("listitem").count(),
        (count) => count === 1,
      );
      assert.equal(
        (await json(`${GALLERY}/large-files/locks`)).locks.length,
        1,
      );
    },
  );
});

describe("attaching", () => {
  inPage(
    "says which files are too large, also while they are sent",
    { who: "ada" },
    async (page) => {
      await visit(page, "/ada/rules/issues/new");
      const input = page.locator("input[type=file]");
      for (const [name, size] of [
        ["a little.bin", 1_200_000],
        ["much.bin", 45_000_000],
      ])
        await input.setInputFiles({
          name,
          mimeType: "",
          buffer: Buffer.alloc(size, 7),
        });
      await until(
        () => page.locator(".uploads .error").allInnerTexts(),
        (all) => all.length === 2 && all.every((it) => /1.0 MB/.test(it)),
      );
      page.problems = page.problems.filter((it) => !/413/.test(it));
    },
  );
});
