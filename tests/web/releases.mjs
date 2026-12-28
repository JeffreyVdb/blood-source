// Releases and topics in a real browser. example_releases.py has what is in vera/pulse: vera owns it, and bo may read it.
import assert from "node:assert/strict";
import { after, before, describe, it } from "node:test";
import { axeSource, launch, openTab, PHONE, visit } from "./browser.mjs";

const { address, people } = JSON.parse(process.env.EXAMPLE);
const PULSE = "/vera/pulse";
const RELEASES = `${PULSE}/releases`;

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
    });
    try {
      await run(page);
      assert.deepEqual(page.problems, []);
    } finally {
      await page.context().close();
    }
  });
}

const button = (page, name) => page.getByRole("button", { name, exact: true });
const link = (page, name) => page.getByRole("link", { name, exact: true });
const field = (page, name) => page.getByRole("textbox", { name, exact: true });
const heading = (page, name) =>
  page.getByRole("heading", { name, exact: true });
const says = (page, words) => page.getByText(words).first().waitFor();

async function api(method, path, body) {
  const answer = await fetch(`${address}/api/v1/repos${PULSE}${path}`, {
    method,
    headers: {
      Authorization: `token ${people.vera.token}`,
      "Content-Type": "application/json",
    },
    body: body && JSON.stringify(body),
  });
  const text = await answer.text();
  assert.ok(answer.ok, `${method} ${path}: ${answer.status} ${text}`);
  return text ? JSON.parse(text) : undefined;
}

describe("pages of releases", { concurrency: 4 }, () => {
  const all = [
    ["vera", RELEASES],
    ["bo", RELEASES],
    ["vera", `${RELEASES}/new`],
    ["vera", `${RELEASES}/deleted`],
    ["vera", `${RELEASES}/edit/v1.1.0`],
    ["vera", `${RELEASES}/edit/v1.0.0`],
    ["bo", `${RELEASES}/tag/v1.0.0`],
    ["vera", `${PULSE}/tags`],
    ["bo", PULSE],
    ["vera", `${PULSE}/settings`],
    ["vera", `${PULSE}/settings/issues`],
    [undefined, "/ada/engine/releases"],
    ["ada", "/ada/workbench/releases"],
    ["bo", "/explore/repos?q=pumps&topic=1"],
  ];
  for (const [who, path] of all)
    for (const viewport of [undefined, PHONE, { width: 320, height: 640 }])
      inPage(
        `${path} for ${who ?? "a stranger"} at ${viewport?.width ?? 1440}`,
        { who, viewport },
        async (page) => {
          const answer = await visit(page, path);
          assert.equal(answer.status(), 200);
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
          const wide = await page.evaluate(
            () =>
              document.documentElement.scrollWidth -
              document.documentElement.clientWidth,
          );
          assert.ok(wide <= 0, `${wide} pixels too wide`);
        },
      );

  inPage("somebody who reads sees no draft", { who: "bo" }, async (page) => {
    await visit(page, RELEASES);
    await heading(page, "First heartbeat").waitFor();
    assert.equal(await page.getByText("v1.1.0", { exact: true }).count(), 0);
    assert.equal(await page.getByText("Draft", { exact: true }).count(), 0);
    assert.equal(await link(page, "New release").count(), 0);
    assert.equal(await page.getByText("Latest", { exact: true }).count(), 1);
    await visit(page, `${RELEASES}/tag/v1.0.0`);
    await says(page, "Before you upgrade");
    const file = link(page, "pulse-linux-x64.tar.gz");
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      file.click(),
    ]);
    assert.equal(download.suggestedFilename(), "pulse-linux-x64.tar.gz");
    assert.equal(await download.failure(), null);
  });

  inPage("topics lead to the others", { who: "bo" }, async (page) => {
    await visit(page, PULSE);
    await link(page, "pumps").click();
    await says(page, "Only repositories with the topic pumps.");
    await page.getByRole("link", { name: "pulse" }).first().waitFor();
    await link(page, "Search in names and descriptions too").click();
    await page.waitForURL("**/explore/repos?q=pumps");
  });
});

describe("writing releases", { concurrency: 1 }, () => {
  inPage("a tag that a rule protects", { who: "vera" }, async (page) => {
    await api("POST", "/tag_protections", {
      name_pattern: "guarded/*",
      whitelist_usernames: [],
    });
    await visit(page, `${RELEASES}/new`);
    await page.locator("#tag").fill("guarded/v1");
    await field(page, "Notes").fill("Kept while it is refused");
    await button(page, "Publish").click();
    await page.locator("#tag[aria-invalid=true]").waitFor();
    await says(page, "A rule protects tags of this name");
    assert.equal(
      await field(page, "Notes").inputValue(),
      "Kept while it is refused",
    );
    await page.locator("#tag").fill("open/v1");
    await button(page, "Publish").click();
    await page.waitForURL(`**${RELEASES}/tag/open/v1`);
  });
  inPage(
    "from nothing to a published release with a file",
    { who: "vera" },
    async (page) => {
      await visit(page, RELEASES);
      await link(page, "New release").click();
      await page.locator("#tag").fill("v0.9.0");
      await says(page, "This tag is there.");
      await page.locator("#tag").fill("");
      await button(page, "Publish").click();
      await says(page, "Enter a tag.");
      await page.locator("#tag").fill("v0.9.0");
      await button(page, "Publish").click();
      await page.locator("#tag[aria-invalid=true]").waitFor();
      await page.locator("#tag").fill("written/v2");
      await page.locator("#target").fill("nowhere");
      await field(page, "Notes").fill("Some **news**");
      await button(page, "Save as draft").click();
      await heading(page, "Edit the release written/v2").waitFor();
      // Only publishing has to find the place.
      await page
        .locator("input[type=file]")
        .last()
        .setInputFiles([
          {
            name: "one.txt",
            mimeType: "text/plain",
            buffer: Buffer.from("one"),
          },
          {
            name: "two <b>.txt",
            mimeType: "text/plain",
            buffer: Buffer.from("two"),
          },
        ]);
      await link(page, "one.txt").waitFor();
      await link(page, "two <b>.txt").waitFor();
      await button(page, "Rename one.txt").click();
      await page.locator("#file-name").fill("two <b>.txt");
      await button(page, "Rename").last().click();
      await says(page, "The release has a file of this name already.");
      await page.locator("#file-name").fill("first.txt");
      await button(page, "Rename").last().click();
      await link(page, "first.txt").waitFor();
      await button(page, "Delete first.txt").click();
      await button(page, "Bring back first.txt").click();
      await link(page, "first.txt").waitFor();
      await button(page, "Publish").click();
      await page.locator("#target[aria-invalid=true]").waitFor();
      await page.locator("#target").fill("main");
      await button(page, "Publish").click();
      await page.waitForURL(`**${RELEASES}/tag/written/v2`);
      await heading(page, "written/v2").waitFor();
      await page
        .locator(".release-notes strong", { hasText: "news" })
        .waitFor();
      assert.deepEqual(
        (await api("GET", "/releases/tags/written%2Fv2")).assets
          .map(({ name }) => name)
          .sort(),
        ["first.txt", "two <b>.txt"],
      );
    },
  );

  inPage(
    "what somebody else wrote meanwhile is not lost",
    { who: "vera" },
    async (page) => {
      const { id } = await api("POST", "/releases", {
        tag_name: "v0.8",
        target_commitish: "main",
        body: "Before",
      });
      await visit(page, `${RELEASES}/edit/v0.8`);
      await field(page, "Notes").fill("Mine");
      await api("PATCH", `/releases/${id}`, { body: "Theirs" });
      await button(page, "Save").click();
      await says(page, "Somebody else changed this while you were writing");
      assert.equal((await api("GET", `/releases/${id}`)).body, "Theirs");
      await button(page, "Save my text").click();
      await page.waitForURL(`**${RELEASES}/tag/v0.8`);
      assert.equal((await api("GET", `/releases/${id}`)).body, "Mine");
    },
  );

  inPage(
    "a change of any other field is not undone unasked",
    { who: "vera" },
    async (page) => {
      const { id } = await api("POST", "/releases", {
        tag_name: "v0.6",
        target_commitish: "main",
        name: "Before",
        body: "Same",
        draft: true,
      });
      const now = () => api("GET", `/releases/${id}`);
      const name = field(page, "Name");
      await visit(page, `${RELEASES}/edit/v0.6`);
      await field(page, "Notes").fill("Mine");
      // The notes are as they were, and still somebody has to decide. The tag is another one, too.
      await api("PATCH", `/releases/${id}`, {
        name: "Theirs",
        tag_name: "v0.6.1",
        prerelease: true,
      });
      await button(page, "Save as draft").click();
      await says(page, "They changed: Tag, Name, Pre-release.");
      assert.equal((await now()).name, "Theirs");
      assert.equal((await now()).body, "Same");
      // Theirs is all of it, not only the notes.
      await button(page, "Use the saved text instead").click();
      assert.equal(await name.inputValue(), "Theirs");
      assert.equal(await page.locator("#tag").inputValue(), "v0.6.1");
      assert.equal(await field(page, "Notes").inputValue(), "Same");
      assert.ok(await page.locator("[name=prerelease]").isChecked());
      // What nobody else touched is no reason to ask, and what was saved here is what the next change begins with.
      await field(page, "Notes").fill("Mine");
      await button(page, "Save as draft").click();
      await page.waitForURL(`**${RELEASES}/edit/v0.6.1`);
      await says(page, "Saved the draft");
      await field(page, "Notes").fill("Mine again");
      await button(page, "Save as draft").click();
      for (let i = 0; i < 100 && (await now()).body !== "Mine again"; i += 1)
        await page.waitForTimeout(100);
      const { body, name: called, tag_name } = await now();
      assert.deepEqual(
        [body, called, tag_name],
        ["Mine again", "Theirs", "v0.6.1"],
      );
      await api("DELETE", `/releases/${id}`);
    },
  );

  inPage(
    "deleted files and releases beyond the first page",
    { who: "vera" },
    async (page) => {
      const { id } = await api("POST", "/releases", {
        tag_name: "v0.5",
        draft: true,
      });
      for (let i = 0; i < 32; i += 1) {
        const answer = await fetch(
          `${address}/api/v1/repos${PULSE}/releases/${id}/assets?name=f${i}`,
          {
            method: "POST",
            headers: {
              Authorization: `token ${people.vera.token}`,
              "Content-Type": "application/octet-stream",
            },
            body: "x",
          },
        );
        const file = await answer.json();
        await api("DELETE", `/releases/${id}/assets/${file.id}`);
        const other = await api("POST", "/releases", {
          tag_name: "many",
          name: `many ${i}`,
          draft: true,
        });
        await api("DELETE", `/releases/${other.id}`);
      }
      await visit(page, `${RELEASES}/edit/v0.5`);
      await button(page, "Bring back f31").waitFor();
      assert.equal(await button(page, "Bring back f0").count(), 0);
      await button(page, "Show more deleted files").click();
      await button(page, "Bring back f0").click();
      await link(page, "f0").waitFor();
      await button(page, "Bring back f1").waitFor();
      assert.equal(await button(page, "Show more deleted files").count(), 0);
      await visit(page, `${RELEASES}/deleted`);
      await button(page, "Bring back many 31").waitFor();
      await link(page, "Next").click();
      await button(page, "Bring back many 0").click();
      await says(page, "The release many 0 is back");
      await api("DELETE", "/releases/tags/many");
      await api("DELETE", `/releases/${id}`);
    },
  );

  inPage(
    "back to a draft, deleted, and brought back",
    { who: "vera" },
    async (page) => {
      await api("POST", "/releases", {
        tag_name: "v0.7",
        target_commitish: "main",
        name: "To go",
      });
      await visit(page, `${RELEASES}/edit/v0.7`);
      await button(page, "Back to draft").click();
      await says(page, "The release is a draft again");
      await button(page, "Publish").waitFor();
      await button(page, "Delete").click();
      await button(page, "Delete release").click();
      await page.waitForURL(`**${RELEASES}`);
      await link(page, "Deleted releases").click();
      await button(page, "Bring back To go").click();
      await says(page, "The release To go is back");
      assert.equal(
        (await api("GET", "/releases")).find(
          ({ tag_name }) => tag_name === "v0.7",
        ).draft,
        true,
      );
      // The tag never went.
      await api("GET", "/tags/v0.7");
    },
  );

  inPage(
    "a tag gets a release, and topics are saved",
    { who: "vera" },
    async (page) => {
      await visit(page, `${PULSE}/tags`);
      await link(page, "Make a release of unreleased").click();
      await says(page, "This tag is there.");
      assert.equal(await page.locator("#tag").inputValue(), "unreleased");
      await visit(page, `${PULSE}/settings`);
      await page.locator("#topics").fill("pumps, Not_Good");
      await page
        .getByRole("region", { name: "Topics" })
        .getByRole("button", { name: "Save topics" })
        .click();
      await page.locator("#topics[aria-invalid=true]").waitFor();
      await page.locator("#topics").fill("pumps, valves");
      await page
        .getByRole("region", { name: "Topics" })
        .getByRole("button", { name: "Save topics" })
        .click();
      await says(page, "The topics are saved.");
      assert.deepEqual((await api("GET", "/topics")).topics, [
        "pumps",
        "valves",
      ]);
      await api("PUT", "/topics", { topics: ["pumps", "embedded", "c.x-1"] });
    },
  );

  inPage("without releases there is no tab", { who: "vera" }, async (page) => {
    await visit(page, `${PULSE}/settings/issues`);
    const box = page.getByRole("checkbox", { name: /^Releases/ });
    await box.uncheck();
    await button(page, "Save").click();
    await says(page, "The settings are saved.");
    assert.equal(await page.locator(`a[href="${RELEASES}"]`).count(), 0);
    await box.check();
    await button(page, "Save").click();
    await page.locator(`a[href="${RELEASES}"]`).waitFor();
  });
});
