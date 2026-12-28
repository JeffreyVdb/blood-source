// Merge requests in a real browser: lists, new ones, conversations at lines, reviews, merging, and the
// settings for it. merges.py has the repositories. ada/engine and ada/strange are only looked at, and each
// test that changes something has a repository of its own.
import assert from "node:assert/strict";
import { after, before, describe, it } from "node:test";
import {
  axeSource,
  contextPool,
  DESKTOP,
  launch,
  openTab,
  savedDraft,
  visit,
} from "./browser.mjs";

const { address, people } = JSON.parse(process.env.EXAMPLE);
const NARROW = { width: 360, height: 740 };
const PHONE = { width: 390, height: 844 };
const NARROWEST = { width: 320, height: 640 };
const at = (name) => `/ada/${name}/pulls/1`;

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

/** One page for each of `who`, a name or a list of names. */
function inPages(name, who, run, options = {}) {
  it(name, { timeout: 60_000 }, async () => {
    const pages = await Promise.all(
      [who].flat().map((one) =>
        openTab(browser, {
          address,
          cookie: people[one]?.cookie,
          ...options,
        }),
      ),
    );
    pages.forEach(noDialogs);
    try {
      await run(...pages);
      for (const page of pages) assert.deepEqual(page.problems, []);
    } finally {
      await Promise.all(pages.map((page) => page.context().close()));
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
  const over = await page.evaluate(
    () => document.documentElement.scrollWidth - innerWidth,
  );
  assert.ok(over <= 0, `${over} pixels too wide`);
}

/** What the API says to somebody. */
async function api(who, method, path, data, own = false) {
  const base = own ? "/api/blood-source/v1" : "/api/v1";
  const answer = await fetch(`${address}${base}/repos/ada/${path}`, {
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
const merge = (name, number = 1) =>
  api("ada", "GET", `${name}/pulls/${number}`);
const talks = async (name) =>
  (await api("ada", "GET", `${name}/pulls/1/conversations`, undefined, true))
    .conversations;
const status = async (name, state) => {
  const { head } = await merge(name);
  await api("ada", "POST", `${name}/statuses/${head.sha}`, {
    context: "build",
    state,
  });
};

const button = (page, name) => page.getByRole("button", { name, exact: true });
const link = (page, name) => page.getByRole("link", { name, exact: true });
const says = (page, words) => page.getByText(words).first().waitFor();
const gone = (page, words) =>
  page.getByText(words).first().waitFor({ state: "detached" });
const box = (page) => page.locator(".merge-box");
const stands = (page, words) =>
  box(page).getByRole("heading", { name: words, exact: true }).waitFor();
const lines = (page, file = 0) => page.locator(".changed-lines").nth(file);
const menuOf = (page) => page.locator(".issue-head .issue-more button").first();
async function until(what, is) {
  for (let left = 80; ; left -= 1) {
    const now = await what();
    if (is(now)) return now;
    assert.ok(left > 0, `still ${JSON.stringify(now)?.slice(0, 600)}`);
    await new Promise((done) => setTimeout(done, 100));
  }
}

const ENGINE = "/ada/engine/pulls";
const STRANGE = "/ada/strange/pulls";
const EVERYWHERE = [
  ["ada", ENGINE],
  [undefined, ENGINE],
  ["bo", `${ENGINE}?state=closed&sort=oldest`],
  ["ada", `${ENGINE}?labels=0&asked=ada&author=nobody-at-all`],
  ["ada", `${ENGINE}/1`],
  ["cleo", `${ENGINE}/1`],
  [undefined, `${ENGINE}/1`],
  ["ada", `${ENGINE}/2`],
  ["bo", `${ENGINE}/3`],
  ["ada", `${ENGINE}/4`],
  ["ada", `${ENGINE}/5`],
  ["ada", `${ENGINE}/6`],
  ["cleo", `${ENGINE}/7`],
  ["bo", `${ENGINE}/8`],
  ["ada", `${ENGINE}/1/commits`],
  ["ada", `${ENGINE}/1/files`],
  [undefined, `${ENGINE}/1/files`],
  ["ada", `${ENGINE}/new`],
  ["cleo", `${ENGINE}/new?base=main&head=cleo/engine:largest-circuit`],
  ["ada", STRANGE],
  ["ada", `${STRANGE}/1`],
  ["ada", `${STRANGE}/1/commits`],
  ["ada", `${STRANGE}/1/files`],
  ["ada", `${STRANGE}/2`],
  ["bo", "/ada/quiet/pulls"],
  ["bo", "/user/waiting"],
  ["ada", "/user/waiting"],
  ["cleo", "/user/waiting"],
  ["bo", "/pulls"],
  ["ada", "/pulls?type=review_requested"],
  ["cleo", "/pulls?type=assigned&state=closed"],
  ["ada", "/ada/engine/settings/merging"],
  ["ada", "/ada/engine/settings/branches"],
];

describe("pages of merge requests", { concurrency: 6 }, () => {
  let pool;
  before(() => (pool = contextPool(browser, { address })));
  after(() => pool.close());
  for (const [who, path] of EVERYWHERE) {
    for (const size of [DESKTOP, NARROW, NARROWEST]) {
      it(
        `${path} for ${who ?? "nobody"}, ${size.width} wide`,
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
            assert.ok(
              !/pull request/i.test(await page.locator("main").innerText()),
            );
            await checkWidth(page);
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

describe("over all repositories", { concurrency: 4 }, () => {
  for (const size of [DESKTOP, PHONE])
    inPages(
      `says what waits, reviews first, ${size.width} wide`,
      ["ada", "bo", "cleo"],
      async (ada, bo, cleo) => {
        const titles = (page) =>
          page
            .locator("main h2")
            .evaluateAll((all) =>
              all.map((one) => one.textContent.replace(/\s*\d+$/, "")),
            );
        const group = (page, name) =>
          page.getByRole("region", { name, exact: true }).locator("li");
        await Promise.all(
          [ada, bo, cleo].map((page) => visit(page, "/user/waiting")),
        );
        assert.equal((await titles(ada))[0], "Give a review");
        await group(ada, "Give a review")
          .filter({ hasText: "ada/engine#6" })
          .waitFor();
        assert.deepEqual(await titles(bo), [
          "Make the changes that a review asks for",
          "Look at failed checks",
          "Merge requests assigned to you",
          "Issues assigned to you",
        ]);
        await group(bo, "Make the changes that a review asks for")
          .filter({ hasText: "Keep the pressure" })
          .waitFor();
        await group(bo, "Look at failed checks")
          .filter({ hasText: "A gauge that shows nothing" })
          .waitFor();
        await says(cleo, "Nothing waits for you");
        for (const page of [ada, bo, cleo]) {
          await checkWidth(page);
          await checkAxe(page);
        }
        // The words of the empty page stay above the drawing.
        const [words, sheet] = await Promise.all(
          [".empty p", ".empty"].map((one) => cleo.locator(one).boundingBox()),
        );
        assert.ok(words.y + words.height < sheet.y + sheet.height - 80);
      },
      { size, touch: size !== DESKTOP },
    );

  inPages("is reached from the menu with the keyboard", "bo", async (page) => {
    await visit(page, "/");
    await page.locator(".account-button").focus();
    await page.keyboard.press("Enter");
    await link(page, "Waiting for you").focus();
    await page.keyboard.press("Enter");
    await page.waitForURL(/\/user\/waiting$/);
    await page.getByRole("heading", { name: "Waiting for you" }).waitFor();
    await link(page, "Write down how the example is made").focus();
    await page.keyboard.press("Enter");
    await page.waitForURL(/\/ada\/quiet\/issues\/1$/);
  });

  inPages("lists merge requests, all in the address", "ada", async (page) => {
    await visit(page, "/user/waiting");
    await page.locator(".account-button").click();
    await link(page, "Your merge requests").click();
    await page.waitForURL(/\/pulls$/);
    await says(page, "You have opened no merge request that is still open.");
    await page.getByRole("link", { name: /^Closed/ }).click();
    await says(page, "Explain pressure");
    await visit(page, "/pulls");
    await link(page, "Waiting for your review").click();
    await page.waitForURL(/type=review_requested/);
    await says(page, "Ring at once");
    await page.getByLabel("Search in merge requests").fill("gauge");
    await page.keyboard.press("Enter");
    await page.waitForURL(/q=gauge/);
    await gone(page, "Ring at once");
    await says(page, "A gauge that shows nothing is broken");
  });

  inPages("asks a stranger to sign in", undefined, async (page) => {
    for (const path of ["/user/waiting", "/pulls"]) {
      // The 401 is what is tested here.
      await page.goto(address + path);
      await page
        .getByRole("heading", { name: "Sign in to see this page" })
        .waitFor();
    }
    page.problems.length = 0;
  });
});

describe("the list", { concurrency: 4 }, () => {
  inPages("says at a glance how things are", undefined, async (page) => {
    await visit(page, ENGINE);
    const row = (words) =>
      page.locator(".rows > li, .issue-rows > li").filter({ hasText: words });
    for (const [title, words] of [
      ["Try plasma", "Draft"],
      ["Close valves", "Has conflicts"],
      ["A gauge that", "Checks failed: 1 of 2 passed"],
      ["A gauge that", "Waits for a review"],
      ["Keep the pressure", "Changes asked for"],
      ["Name the largest", "cleo:largest-circuit"],
    ])
      assert.ok(
        (await row(title).first().innerText()).includes(words),
        `${title}: ${words}`,
      );
  });

  inPages("is narrowed, all in the address", "ada", async (page) => {
    await visit(page, "/ada/engine");
    await page.keyboard.press("g");
    await page.keyboard.press("m");
    await page.waitForURL(/\/pulls$/);
    await says(page, "Ring at once");
    await button(page, "About you").click();
    await link(page, "Waiting for your review").click();
    await page.waitForURL(/asked=ada/);
    await gone(page, "Try plasma instead of water");
    await says(page, "Ring at once");
    await link(page, "Show all")
      .or(link(page, "Clear the filters"))
      .or(page.locator(".chosen > a"))
      .first()
      .click();
    await says(page, "Try plasma instead of water");
    await page.getByRole("link", { name: /^Closed/ }).click();
    await says(page, "Explain pressure");
    await page
      .getByRole("searchbox", { name: "Search in merge requests" })
      .fill("water");
    await gone(page, "Explain pressure");
    await says(page, "Heat water twice");
  });

  inPages(
    "and all its pages are gone when it is switched off",
    "ada",
    async (page) => {
      await visit(page, "/ada/switched-off/settings/issues");
      await page.getByRole("checkbox", { name: /^Merge requests/ }).uncheck();
      await button(page, "Save").click();
      await says(page, "The settings are saved.");
      await page
        .getByRole("navigation", { name: "ada/switched-off" })
        .getByRole("link", { name: /^Merge requests/ })
        .waitFor({ state: "detached" });
      for (const path of ["", "/1", "/1/files", "/new"]) {
        const answer = await fetch(
          `${address}/api/blood-source/v1/page/ada/switched-off/pulls${path}`,
          { headers: { Authorization: `token ${people.ada.token}` } },
        );
        assert.equal(answer.status, 404, path);
      }
      await visit(page, "/ada/switched-off/pulls/1");
      await says(page, "Nothing here");
    },
  );
});

describe("a new one", { concurrency: 4 }, () => {
  inPages("comes from comparing two branches", "ada", async (page) => {
    await visit(page, "/ada/new-one/compare/main...later");
    await link(page, "New merge request").click();
    await page.waitForURL(/\/pulls\/new\?/);
    const title = page.getByLabel("Title");
    await title.waitFor();
    assert.equal(await title.inputValue(), "Something for later");
    await says(page, "1 file changed");
    await title.fill("Bring later");
    await page.locator("textarea[name=body]").fill("For **later**.");
    await page.getByRole("checkbox", { name: /It is a draft/ }).check();
    await button(page, "Choose reviewers").click();
    await page.getByRole("checkbox", { name: /Bo Lind/ }).click();
    await page.keyboard.press("Escape");
    await button(page, "Open the merge request").click();
    await page.waitForURL(/\/pulls\/2$/);
    await stands(page, "It is still a draft");
    const made = await merge("new-one", 2);
    assert.equal(made.draft, true);
    assert.deepEqual(
      made.requested_reviewers.map(({ login }) => login),
      ["bo"],
    );
    // The same two branches a second time.
    await visit(page, "/ada/new-one/pulls/new?base=main&head=later");
    await page.getByRole("link", { name: "merge request #2" }).waitFor();
    assert.equal(await button(page, "Open the merge request").count(), 0);
    await visit(page, "/ada/new-one/pulls/new?base=topic&head=main");
    await says(page, "has all of these commits already");
  });

  inPages(
    "asks before it shows private commits, and says when it stops",
    ["cleo", "bo"],
    async (page, other) => {
      const pushMore = async () => {
        const path = `${address}/api/v1/repos/cleo/quiet/contents/hidden.txt`;
        const headers = {
          Authorization: `token ${people.cleo.token}`,
          "Content-Type": "application/json",
        };
        const there = await fetch(`${path}?ref=hidden`, { headers });
        const { sha } = await there.json();
        const body = { content: btoa("2"), sha, branch: "hidden" };
        const answer = await fetch(path, {
          method: "PUT",
          headers,
          body: JSON.stringify({ ...body, message: "One more" }),
        });
        assert.equal(answer.status, 200);
      };
      await visit(
        page,
        "/ada/share-it/pulls/new?base=main&head=cleo%2Fquiet%3Ahidden",
      );
      const yes = page.getByRole("checkbox", {
        name: /Show the commits to everybody/,
      });
      await says(page, "cleo/quiet is private, and this repository is not.");
      await button(page, "Open the merge request").click();
      await says(page, "Without this the merge request cannot be opened.");
      assert.equal(await yes.getAttribute("aria-invalid"), "true");
      await checkAxe(page);
      await page.setViewportSize(NARROWEST);
      await checkWidth(page);
      await page.setViewportSize(DESKTOP);
      await yes.check();
      await button(page, "Open the merge request").click();
      await page.waitForURL(/\/pulls\/1$/);
      await button(page, "Stop showing new commits").click();
      await says(page, "because its repository is private");
      const first = (await merge("share-it")).head.sha;
      await pushMore();
      assert.equal((await merge("share-it")).head.sha, first);
      await checkAxe(page);
      await page.setViewportSize(NARROWEST);
      await checkWidth(page);
      await page.setViewportSize(DESKTOP);
      // Bo may not know that there is a private repository.
      await visit(other, at("share-it"));
      await says(other, "because of who may read the two repositories");
      assert.equal(await button(other, "Show new commits").count(), 0);
      assert.equal(await other.getByText("is private").count(), 0);
      await button(page, "Show new commits").click();
      await says(page, "agreed that its commits are shown here");
      await until(
        () => merge("share-it"),
        ({ head }) => head.sha !== first,
      );
    },
  );

  inPages("keeps what was typed until it is sent", "bo", async (page) => {
    const path = "/ada/drafts/pulls/new?base=main&head=later";
    await visit(page, path);
    await page.locator("textarea[name=body]").fill("Not finished");
    await savedDraft(page, "Not finished");
    await visit(page, path);
    assert.equal(
      await page.locator("textarea[name=body]").inputValue(),
      "Not finished",
    );
  });
});

describe("conversations at lines", { concurrency: 4 }, () => {
  inPages(
    "are begun, answered, resolved and opened again",
    ["ada", "bo"],
    async (page, other) => {
      await visit(page, `${at("talk-here")}/files`);
      const third = lines(page).locator("ins").first();
      await third.hover();
      await page.locator(".line-add").first().click();
      await page.locator(".talk-new textarea").fill("Better, **thank you**.");
      await page.keyboard.press("Control+Enter");
      const talk = page.locator(".talk").filter({ hasText: "thank you" });
      await talk.locator("strong", { hasText: "thank you" }).waitFor();
      assert.equal(await page.locator(".talk-new").count(), 0);

      await visit(other, at("talk-here"));
      const id = (await talks("talk-here")).find(
        ({ comments }) => comments[0].body === "Is this the third one?",
      ).id;
      const there = other.locator(`#conversation-${id}`);
      await button(there, "Reply").click();
      await there.locator("textarea").fill("It is.");
      await button(there, "Reply").click();
      await there.locator(".text-card").filter({ hasText: "It is." }).waitFor();
      await button(there, "Resolve").click();
      await there.getByText(/Resolved by Bo Lind, 2 comments/).waitFor();
      assert.equal(
        (await talks("talk-here")).filter(({ resolved }) => resolved).length,
        1,
      );
      await there.getByRole("button", { name: /Resolved by/ }).click();
      await button(there, "Open it again").click();
      await button(there, "Resolve").waitFor();
    },
  );

  inPages("work with the keyboard alone", "ada", async (page) => {
    await visit(page, `${at("keys-only")}/files`);
    await lines(page).focus();
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("ArrowDown");
    await page.keyboard.press("Shift+ArrowDown");
    await page.waitForURL(/#a\.txt:[LR]\d+-[LR]?\d+/);
    await page.keyboard.press("c");
    await page.locator(".talk-new textarea").waitFor();
    assert.equal(
      await page.evaluate(() => document.activeElement.tagName),
      "TEXTAREA",
    );
    await page.keyboard.type("By keys");
    await page.keyboard.press("Control+Enter");
    const made = page.locator(".talk").filter({ hasText: "By keys" });
    await made.waitFor();
    // It has the focus, and the keys go from one to the next.
    await until(
      () => made.evaluate((it) => it.contains(document.activeElement)),
      Boolean,
    );
    await page.keyboard.press("p");
    await page.keyboard.press("n");
    await until(
      () =>
        page.evaluate(() => document.activeElement.classList.contains("talk")),
      Boolean,
    );
    // By numbers, for whoever does not see the lines.
    await button(page, "Comment on lines of a.txt").focus();
    await page.keyboard.press("Enter");
    await page.getByLabel("From line").filter({ visible: true }).fill("39");
    await page.getByLabel("To line").filter({ visible: true }).fill("40");
    await page.keyboard.press("Enter");
    await page.getByLabel("Lines 39 to 40: your comment").fill("By numbers");
    await page.keyboard.press("Control+Enter");
    await page.locator(".talk").filter({ hasText: "By numbers" }).waitFor();
    const all = await talks("keys-only");
    const found =
      all.find(({ comments }) =>
        comments.some(({ body }) =>
          JSON.stringify(body).includes("By numbers"),
        ),
      ) ?? all.at(-1);
    assert.deepEqual([found.first, found.last], [39, 40]);
  });

  inPages(
    "gather in a review that nobody sees before",
    ["ada", "bo"],
    async (page, other) => {
      await visit(page, `${at("review-it")}/files`);
      await lines(page).locator("ins").first().hover();
      await page.locator(".line-add").first().click();
      await page.locator(".talk-new textarea").fill("Only for me at first");
      await button(page, "Begin a review").click();
      await says(page, "Your review is not sent. 1 comment");
      await visit(other, at("review-it"));
      assert.equal(await other.getByText("Only for me at first").count(), 0);
      await button(page, "Finish the review").click();
      await page.getByRole("radio", { name: /^Ask for changes/ }).check();
      await page.locator(".dialog textarea").fill("One thing");
      await button(page, "Send the review").click();
      await says(page, "You have asked for changes.");
      await visit(other, at("review-it"));
      await says(other, "Only for me at first");
      await says(other, "Ada Fox asked for changes.");
      // Whoever opened it can only comment.
      await visit(other, `${at("review-it")}/files`);
      await button(other, "Give a review").click();
      await says(other, "You opened this merge request");
      assert.equal(
        await other.getByRole("radio", { name: /^Approve/ }).count(),
        0,
      );
    },
  );

  inPages(
    "do not send unseen what was written in another window",
    ["ada", "ada"],
    async (page, other) => {
      const text = (it) => it.locator(".dialog textarea");
      const own = `/api/blood-source/v1/repos${at("two-windows")}/pending-review`;
      const keep = (it, body) =>
        it.evaluate(
          ([url, body]) =>
            fetch(url, {
              method: "PUT",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ body }),
            }).then(({ status }) => status),
          [own, body],
        );
      await visit(page, `${at("two-windows")}/files`);
      await button(page, "Give a review").click();
      await text(page).fill("From the first window");
      await visit(other, `${at("two-windows")}/files`);
      assert.equal(await keep(other, "From the second window"), 200);
      await button(page, "Send the review").click();
      await says(page, "This review has changed in another window");
      await says(page, "From the second window");
      assert.equal(await text(page).inputValue(), "From the first window");
      // Nor is it thrown away: asked a second time, it shows what there is now.
      assert.equal(await keep(other, "The second window again"), 200);
      await button(page, "Throw the review away").click();
      await button(page, "Throw the review away").click();
      await says(page, "You have changed this review in another window");
      assert.equal(await text(page).inputValue(), "The second window again");
      await text(page).fill("From the first window");
      // Whoever has seen both decides.
      await button(page, "Send the review").click();
      await page.locator(".dialog").waitFor({ state: "detached" });
      await visit(other, at("two-windows"));
      await says(other, "From the first window");
      // The browser itself says that a request was refused.
      page.problems = page.problems.filter((it) => !it.includes("409"));
    },
  );

  inPages("stay readable when their lines are gone", "ada", async (page) => {
    await visit(page, `${at("outdated")}/files`);
    await page
      .getByRole("heading", {
        name: "1 conversation about lines that have changed",
      })
      .waitFor();
    const talk = page.locator(".outdated-talks .talk");
    await talk.scrollIntoViewIfNeeded();
    await until(
      () => talk.innerText(),
      (words) =>
        words.includes("the fortieth") &&
        words.includes("This line will change.") &&
        words.includes("Outdated"),
    );
    await visit(page, at("outdated"));
    await says(page, "Outdated");
  });

  inPages("are changed, deleted and brought back", "ada", async (page) => {
    await api(
      "ada",
      "POST",
      "edit-it/pulls/1/conversations",
      { path: "a.txt", side: "new", first: 3, last: 3, body: "Frist" },
      true,
    );
    await visit(page, at("edit-it"));
    const talk = page.locator(".talk");
    const menu = talk.locator(".text-card > header > .icon-button");
    await menu.click();
    await page
      .getByRole("button", { name: /^(Edit|Change)/ })
      .filter({ visible: true })
      .last()
      .click();
    await talk.locator("textarea").fill("First");
    await page.keyboard.press("Control+Enter");
    await talk.getByText("First", { exact: true }).waitFor();
    await menu.click();
    await page
      .getByRole("button", { name: /^Delete/ })
      .filter({ visible: true })
      .last()
      .click();
    await page
      .locator(".dialog")
      .getByRole("button", { name: /^Delete/ })
      .click();
    await says(page, "This comment was deleted.");
    await button(page, "Bring back").click();
    await talk.getByText("First", { exact: true }).waitFor();
  });

  inPages(
    "are begun with a finger",
    "ada",
    async (page) => {
      await visit(page, `${at("phone")}/files`);
      await lines(page).scrollIntoViewIfNeeded();
      const place = await lines(page).locator("ins").first().boundingBox();
      const edge = await lines(page).boundingBox();
      await page.touchscreen.tap(edge.x + 14, place.y + place.height / 2);
      await page.waitForURL(/#a\.txt:/);
      await page.locator(".line-add").first().tap();
      await page.locator(".talk-new textarea").fill("From the train");
      await checkWidth(page);
      await checkAxe(page);
      await button(page, "Comment").tap();
      await page
        .locator(".talk")
        .filter({ hasText: "From the train" })
        .waitFor();
    },
    { size: NARROW, touch: true },
  );
});

describe("merging", { concurrency: 4 }, () => {
  inPages(
    "ends with the branch deleted, and brings it back",
    "ada",
    async (page) => {
      await visit(page, at("merge-now"));
      await stands(page, "It is ready to be merged");
      await button(page, "Merge…").click();
      await page.getByLabel("Title of the commit").fill("Bring both lines");
      await page
        .getByRole("checkbox", { name: /Delete the branch topic/ })
        .check();
      await button(page, "Merge now").click();
      await stands(page, "Merged");
      const now = await merge("merge-now");
      assert.equal(now.merged, true);
      const commit = await api(
        "ada",
        "GET",
        `merge-now/git/commits/${now.merge_commit_sha}`,
      );
      assert.ok(commit.commit.message.startsWith("Bring both lines"));
      await button(page, "Bring the branch back").click();
      await button(page, "Delete the branch").waitFor();
      await api("ada", "GET", "merge-now/branches/topic");
    },
  );

  inPages("as one commit", "bo", async (page) => {
    await visit(page, at("squash-it"));
    await button(page, "Merge…").click();
    await page
      .getByLabel("How", { exact: true })
      .selectOption({ label: "Squashed into one commit" });
    await page.getByLabel("Title of the commit").fill("");
    await button(page, "Merge now").click();
    await says(page, "Enter a title for the commit.");
    await page.getByLabel("Title of the commit").fill("Both at once");
    await button(page, "Merge now").click();
    await stands(page, "Merged");
    const [last] = await api("ada", "GET", "squash-it/commits?limit=1");
    assert.ok(last.commit.message.startsWith("Both at once"));
    assert.equal(last.parents.length, 1);
  });

  inPages(
    "by two at once ends in one clear state for both",
    ["ada", "bo"],
    async (one, two) => {
      for (const page of [one, two]) {
        await visit(page, at("race"));
        await button(page, "Merge…").click();
      }
      await Promise.all(
        [one, two].map((page) => button(page, "Merge now").click()),
      );
      await Promise.all([one, two].map((page) => stands(page, "Merged")));
      const all = await api("ada", "GET", "race/commits?limit=50");
      assert.equal(all.filter(({ parents }) => parents.length === 2).length, 1);
    },
  );

  inPages(
    "does not merge what nobody has seen",
    ["ada", "bo"],
    async (page) => {
      await visit(page, at("stale-tab"));
      await button(page, "Merge…").click();
      const file = await api("bo", "GET", "stale-tab/contents/b.txt?ref=topic");
      await api("bo", "PUT", "stale-tab/contents/b.txt", {
        content: Buffer.from("one\n").toString("base64"),
        sha: file.sha,
        branch: "topic",
        message: "Quickly",
      });
      await button(page, "Merge now").click();
      await page.locator(".merge-form .notice.fail").waitFor();
      assert.equal((await merge("stale-tab")).merged, false);
      // The page knows the new commits now, and the next try works.
      await page.getByRole("link", { name: /^Commits ?3/ }).waitFor();
      if (await button(page, "Merge…").count())
        await button(page, "Merge…").click();
      await button(page, "Merge now").click();
      await stands(page, "Merged");
    },
  );

  inPages(
    "waits for the rules, and happens by itself",
    ["bo", "ada"],
    async (page, admin) => {
      await visit(page, at("protect"));
      await stands(page, "Something is still missing");
      await says(page, "0 of 1 approval that the rules ask for.");
      await says(page, "has not reported yet: build");
      await button(page, "Merge…").click();
      assert.equal(await button(page, "Merge anyway").count(), 0);
      await button(page, "Merge when ready").click();
      await says(page, "wants it to be merged by itself");
      await button(page, "Take that back").click();
      await gone(page, "wants it to be merged by itself");
      await button(page, "Merge…").click();
      await button(page, "Merge when ready").click();
      await says(page, "wants it to be merged by itself");
      // Who administers the repository may go past the rule, and is told so.
      await visit(admin, at("protect"));
      await button(admin, "Merge…").click();
      await says(admin, "against the rules of the branch");
      await button(admin, "Merge anyway").waitFor();
      await button(admin, "Cancel").click();
      await visit(admin, `${at("protect")}/files`);
      await button(admin, "Give a review").click();
      await admin.getByRole("radio", { name: /^Approve/ }).check();
      await button(admin, "Send the review").click();
      await says(admin, "You have approved the changes.");
      assert.equal((await merge("protect")).merged, false);
      await status("protect", "success");
      // The page asks again by itself.
      await box(page)
        .getByRole("heading", { name: "Merged", exact: true })
        .waitFor({ timeout: 25_000 });
    },
  );

  inPages(
    "says what is in conflict and how to solve it",
    "ada",
    async (page) => {
      await visit(page, `${ENGINE}/3`);
      await stands(page, "It cannot be merged yet");
      await box(page).getByText("src/valve/valve.blood").waitFor();
      assert.equal(await button(page, "Merge…").count(), 0);
      await says(page, "How to solve them");
      await page.getByText("How to solve them").click();
      assert.ok(
        (await page.locator(".merge-commands").textContent()).includes(
          "git merge origin/main",
        ),
      );
    },
  );

  inPages("is not offered to who only reads", "cleo", async (page) => {
    await visit(page, at("reader"));
    await says(
      page,
      "Only those who may write to this repository can merge it.",
    );
    for (const name of [
      "Merge…",
      "Close the merge request",
      "Change the title",
      "Choose reviewers",
    ])
      assert.equal(await button(page, name).count(), 0, name);
    await page.getByRole("textbox", { name: "New comment" }).fill("I read it.");
    await button(page, "Comment").click();
    await page
      .locator(".text-card")
      .filter({ hasText: "I read it." })
      .waitFor();
  });
});

describe("one merge request", { concurrency: 4 }, () => {
  inPages("is closed, opened, a draft and ready", "bo", async (page) => {
    await visit(page, at("close-it"));
    await page.getByRole("textbox", { name: "New comment" }).fill("Not now.");
    await button(page, "Comment and close").click();
    await stands(page, "Closed without merging");
    await says(page, "Not now.");
    await button(page, "Open it again").click();
    await stands(page, "It is ready to be merged");
    await menuOf(page).click();
    await button(page, "Make it a draft").click();
    await stands(page, "It is still a draft");
    assert.equal((await merge("close-it")).draft, true);
    await button(page, "Mark it as ready").first().click();
    await stands(page, "It is ready to be merged");
    assert.equal((await merge("close-it")).title, "Say two lines better");
  });

  inPages(
    "goes into another branch, and gets its new commits",
    "ada",
    async (page) => {
      await api("ada", "POST", "branches/contents/more.txt", {
        content: "bW9yZQo=",
        branch: "main",
        message: "More on main",
      });
      await visit(page, at("branches"));
      await says(page, "has 1 commit that is not in this branch");
      await button(page, "Update by merging").click();
      await gone(page, "has 1 commit that is not in this branch");
      await page
        .getByRole("link", { name: /^Commits ?4|^Commits ?3/ })
        .waitFor();
      await menuOf(page).click();
      await button(page, "Change the target branch").click();
      await page.locator(".dialog").getByText("later", { exact: true }).click();
      await until(
        () => merge("branches"),
        ({ base }) => base.ref === "later",
      );
      await page.locator(".merge-stand").getByText("later").waitFor();
    },
  );

  inPages(
    "takes reviewers, labels, people and a milestone",
    "ada",
    async (page) => {
      await visit(page, at("facts"));
      const facts = page.locator(".issue-beside");
      await button(page, "Choose labels").click();
      await page.getByRole("checkbox", { name: /^bug/ }).click();
      await page.keyboard.press("Escape");
      await facts.locator("a.chip", { hasText: "bug" }).waitFor();
      await button(page, "Take it on").click();
      await facts.getByText("Ada Fox").first().waitFor();
      await button(page, "Choose a milestone").click();
      await page.getByRole("radio", { name: /0\.3/ }).click();
      await facts.getByRole("link", { name: "0.3" }).waitFor();
      await button(page, "Choose reviewers").click();
      await page.getByRole("checkbox", { name: /Ada Fox/ }).click();
      await page.keyboard.press("Escape");
      await facts.getByText("Asked").waitFor();
      const now = await merge("facts");
      assert.deepEqual(
        [
          now.labels[0].name,
          now.assignees[0].login,
          now.milestone.title,
          now.requested_reviewers[0].login,
        ],
        ["bug", "ada", "0.3", "ada"],
      );
    },
  );
});

describe("settings", { concurrency: 4 }, () => {
  inPages("say which ways to merge there are", "ada", async (page) => {
    await visit(page, "/ada/settings/settings/merging");
    for (const name of [
      /^With a merge commit/,
      /^Rebased All|^Rebased Each commit is made again on top of the other branch\. There/,
    ])
      await page.getByRole("checkbox", { name }).uncheck();
    await button(page, "Save").click();
    await says(page, "This way is not allowed.");
    await page.locator("[name=default_merge_style]").selectOption("squash");
    await page
      .getByRole("checkbox", { name: /^Delete the branch after/ })
      .check();
    await button(page, "Save").click();
    await says(page, "The settings for merging are saved.");
    await visit(page, at("settings"));
    await button(page, "Merge…").click();
    const ways = await page
      .getByLabel("How")
      .locator("option")
      .allTextContents();
    assert.equal(ways[0], "Squashed into one commit");
    assert.ok(!ways.includes("With a merge commit"));
    assert.ok(
      await page
        .getByRole("checkbox", { name: /Delete the branch topic/ })
        .isChecked(),
    );
  });

  inPages(
    "protect a branch, change the rule and delete it",
    "ada",
    async (page) => {
      await visit(page, "/ada/restore/settings/branches");
      await says(page, "No branch is protected.");
      await button(page, "Protect a branch").click();
      await page.getByLabel("Branch or pattern").fill("main");
      await page
        .getByLabel("Who may push directly?", { exact: true })
        .selectOption("listed");
      await button(page, "Protect").click();
      await says(page, "Choose somebody below");
      await button(page, "Choose people and teams").first().click();
      await page.getByRole("checkbox", { name: /Bo Lind/ }).click();
      await page.keyboard.press("Escape");
      await page.getByLabel("How many approvals does it need?").fill("2");
      await page
        .getByRole("checkbox", { name: /^Checks have to pass/ })
        .check();
      await page
        .getByRole("checkbox", { name: /^Take signed commits only/ })
        .check();
      await page.getByLabel("Which ones?").fill("build\n\nlint\nbuild");
      await checkAxe(page);
      await button(page, "Protect").click();
      await says(
        page,
        "Only some may push. A merge needs 2 approvals. 2 checks have to pass: build and lint.",
      );
      const [rule] = await api("ada", "GET", "restore/branch_protections");
      assert.deepEqual(rule.push_whitelist_usernames, ["bo"]);
      assert.deepEqual(rule.status_check_contexts, ["build", "lint"]);
      assert.equal(rule.require_signed_commits, true);
      await button(page, "Change the rule for main").click();
      await page
        .getByLabel("Who may push directly?", { exact: true })
        .selectOption("nobody");
      await button(page, "Save").click();
      await says(page, "Nobody pushes directly.");
      for (const name of ["release/*", "release/0.*"]) {
        await button(page, "Protect a branch").click();
        await page.getByLabel("Branch or pattern").fill(name);
        await button(page, "Protect").click();
        await button(page, `More for ${name}`).waitFor();
      }
      // A rule for one branch stays before all patterns.
      await button(page, "More for release/*").click();
      await button(page, "Move down").waitFor();
      assert.equal(await button(page, "Move up").count(), 0);
      await page.keyboard.press("Escape");
      await button(page, "More for release/0.*").click();
      await button(page, "Move up").click();
      await until(
        () => page.locator(".rules code").allTextContents(),
        (names) => names.join() === "main,release/0.*,release/*",
      );
      await button(page, "More for main").click();
      await button(page, "Delete the rule").filter({ visible: true }).click();
      await page
        .locator(".dialog")
        .getByRole("button", { name: "Delete the rule" })
        .click();
      await until(
        () => api("ada", "GET", "restore/branch_protections"),
        (all) => all.length === 2,
      );
    },
  );
});
