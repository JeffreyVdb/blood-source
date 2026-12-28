// Commits, the graph, diffs, comparisons, branches and tags in a real browser, on the
// repositories of example_history.py. run.py starts the server.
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
const API = "/api/blood-source/v1";
const NARROW = { width: 320, height: 640 };

let browser;
/** The addresses of commits, by the beginning of their subject. */
const commits = {};
before(async () => {
  browser = await launch();
  const headers = { Cookie: people.ada.cookie };
  for (const name of [
    "strange",
    "strange-256",
    "pictures",
    "too-large",
    "signed",
  ]) {
    const answer = await fetch(`${address}${API}/page/ada/${name}/graph`, {
      headers,
    });
    const page = await answer.json();
    for (const { subject, id } of page.commits)
      commits[`${name}: ${subject}`] = `/ada/${name}/commit/${id}`;
  }
});
after(() => browser.close());
const at = (name, begin) => {
  const key = Object.keys(commits).find((k) =>
    k.startsWith(`${name}: ${begin}`),
  );
  assert.ok(key, `no commit ${begin} in ${name}`);
  return commits[key];
};

/** A test with a page of its own. No script of a repository may run, and nothing may complain. */
function inPage(name, options, run) {
  it(name, { timeout: 60_000 }, async () => {
    const { who = "ada", ...rest } = options;
    const cookie = people[who]?.cookie;
    const page = await openTab(browser, { address, cookie, ...rest });
    page.on("dialog", (dialog) => {
      page.problems.push(`a script ran: ${dialog.message()}`);
      return dialog.dismiss();
    });
    try {
      await run(page);
      assert.deepEqual(page.problems, []);
    } finally {
      await page.context().close();
    }
  });
}

async function checkPage(page) {
  const [inner, wide] = await page.evaluate(() => [
    innerWidth,
    document.documentElement.scrollWidth,
  ]);
  assert.ok(wide <= inner, `${wide} pixels wide in a window of ${inner}`);
  await page.evaluate(axeSource);
  const found = await page.evaluate(() =>
    window.axe.run(document, { resultTypes: ["violations"] }),
  );
  const words = found.violations.map(
    (v) =>
      `${v.id}: ${v.nodes
        .slice(0, 4)
        .map((n) => n.html)
        .join(" | ")}`,
  );
  assert.deepEqual(words, []);
}

const rows = (page) => page.locator(".commit-row");
const file = (page, path) => page.locator(`.diff-file[data-path="${path}"]`);
const focused = (page) =>
  page.evaluate(() => document.activeElement?.textContent?.trim());

const EVERYWHERE = {
  "all branches": () => "/ada/strange/graph",
  "a branch in SHA-256": () => "/ada/strange-256/commits/branch/main",
  "a long history": () => "/ada/long/commits/branch/main",
  "the history of a file": () =>
    "/ada/strange/commits/branch/main/src/new%20name.txt",
  "every kind of change": () => at("strange", "Change every kind"),
  "the same in SHA-256": () => at("strange-256", "Change every kind"),
  "an octopus merge": () => at("strange", "Merge three"),
  "a commit without words": () => at("strange", "") && commits["strange: "],
  "an empty commit": () => at("strange", "An empty commit"),
  images: () => at("pictures", "Draw it again"),
  "commits with signatures": () => "/ada/signed/commits/branch/main",
  "a signature": () => at("signed", "Signed by Ada"),
  "too many files": () => at("too-large", "A million files"),
  "a comparison": () => "/ada/strange/compare/main...topic/ahead",
  "nothing in common": () => "/ada/strange/compare/main...alone",
  "an unknown name": () => "/ada/strange/compare/main...%3Cimg%20src=x%3E",
  branches: () => "/ada/strange/branches",
  "a search without result": () => "/ada/strange/branches?q=nothing",
  tags: () => "/ada/strange/tags",
};

describe("pages of history", { concurrency: 6 }, () => {
  let pool;
  before(() => (pool = contextPool(browser, { address })));
  after(() => pool.close());
  for (const [name, where] of Object.entries(EVERYWHERE))
    for (const [device, size] of Object.entries({
      desktop: DESKTOP,
      phone: PHONE,
      narrow: NARROW,
    }))
      it(`${name}, ${device}`, { timeout: 60_000 }, async () => {
        const page = await pool.open({
          cookie: people.ada.cookie,
          size,
          touch: size !== DESKTOP,
        });
        page.on("dialog", (dialog) => {
          page.problems.push(`a script ran: ${dialog.message()}`);
          return dialog.dismiss();
        });
        try {
          await visit(page, where());
          await checkPage(page);
          assert.deepEqual(page.problems, []);
        } finally {
          await page.close();
        }
      });

  inPage(
    "a private repository is not there for others",
    { who: "bo" },
    async (page) => {
      for (const where of [
        "/ada/strange/graph",
        at("strange", "Begin"),
        "/ada/strange/compare/main...alone",
      ]) {
        await visit(page, where);
        assert.equal(
          await page.locator("main h1").textContent(),
          "Nothing here",
        );
      }
    },
  );
});

describe("commits", { concurrency: 5 }, () => {
  inPage(
    "more of them come by scrolling, each once, and are still there on return",
    {},
    async (page) => {
      await visit(page, "/ada/long/commits/branch/main");
      for (
        let count = await rows(page).count();
        count < 600;
        count = await rows(page).count()
      ) {
        await page.keyboard.press("End");
        await rows(page).nth(count).waitFor({ state: "attached" });
      }
      const ids = await page.locator(".commit-id").allTextContents();
      assert.equal(new Set(ids).size, ids.length);
      // All rows are as high as the drawing beside them says.
      // Blocks draw their rows when they come near, so the last ones may need a moment.
      await page.waitForFunction(() =>
        [...document.querySelectorAll(".commit-block")].every(
          (b) =>
            b.offsetHeight === b.querySelectorAll(".commit-row").length * 44,
        ),
      );
      const before = await rows(page).count();
      await rows(page).last().locator(".commit-subject").click();
      await page.locator(".commit-title").waitFor();
      await page.goBack();
      await rows(page).first().waitFor();
      await page.waitForFunction(
        (n) => document.querySelectorAll(".commit-row").length >= n,
        before,
      );
    },
  );

  inPage(
    "the graph has a cell for every commit on the screen",
    {},
    async (page) => {
      await visit(page, "/ada/strange/graph");
      const cells = page.locator(".graph :is(.red, .white)");
      assert.equal(await cells.count(), await rows(page).count());
      // Two tags, on two commits.
      assert.equal(await page.locator(".graph .white").count(), 2);
    },
  );

  inPage(
    "j and k go through the list, and Enter opens a commit",
    {},
    async (page) => {
      await visit(page, "/ada/strange/graph");
      await page.keyboard.press("j");
      assert.equal(await focused(page), "And further still");
      await page.keyboard.press("j");
      await page.keyboard.press("j");
      await page.keyboard.press("k");
      assert.equal(await focused(page), "And further");
      await page.keyboard.press("Enter");
      await page.locator(".commit-title", { hasText: "And further" }).waitFor();
    },
  );

  inPage(
    "the history of a file goes on under its old name",
    {},
    async (page) => {
      await visit(page, "/ada/strange/commits/branch/main/src/new%20name.txt");
      assert.equal(await rows(page).count(), 3);
      assert.match(await rows(page).last().textContent(), /as old name\.txt/);
      await rows(page)
        .last()
        .getByRole("link", { name: /Browse/ })
        .click();
      await page.waitForURL(/\/src\/commit\/\w+\/old%20name\.txt$/);
    },
  );
});

describe("a commit", { concurrency: 6 }, () => {
  inPage(
    "its message has links to the web and nothing else",
    {},
    async (page) => {
      await visit(page, at("strange", "Change every kind"));
      const links = await page
        .locator(".commit-body a")
        .evaluateAll((all) => all.map((a) => [a.href, a.rel]));
      const rel = "nofollow noopener noreferrer external";
      assert.deepEqual(links, [
        ["https://example.org/pumps?a=1&b=2", rel],
        ["https://example.org/", rel],
      ]);
      assert.equal(await page.locator("main img").count(), 0);
      assert.equal(await page.locator(".trailers a[href='/ada']").count(), 1);
    },
  );

  inPage("unchanged lines open step by step", {}, async (page) => {
    await visit(page, at("strange", "Change every kind"));
    const pump = file(page, "src/pump.blood");
    const text = () =>
      pump
        .locator("pre")
        .allTextContents()
        .then((all) => all.join(""));
    assert.doesNotMatch(await text(), /number 2 \*\//);
    const gaps = await pump.locator(".gap").count();
    await pump
      .getByRole("button", { name: /Show the next/ })
      .first()
      .click();
    await page.waitForFunction(() =>
      /number 2 \*\//.test(
        document.querySelector('[data-path="src/pump.blood"]').textContent,
      ),
    );
    assert.equal(await pump.locator(".gap").count(), gaps);
    await pump.locator(".gap-all").first().click();
    await page.waitForFunction(
      (n) =>
        document.querySelectorAll('[data-path="src/pump.blood"] .gap')
          .length ===
        n - 1,
      gaps,
    );
    assert.match(
      await text(),
      /number 1 \*\/[^]*number 6 \*\/[^]*number 7 \*\//,
    );
  });

  inPage("two columns are remembered, and stay in line", {}, async (page) => {
    await visit(page, at("strange", "Change every kind"));
    await page.keyboard.press("u");
    const notes = file(page, "notes.txt");
    await notes.locator(".split").waitFor();
    const heights = await notes
      .locator(".changed-lines")
      .evaluateAll((all) => all.map((one) => one.offsetHeight));
    assert.equal(heights[0], heights[1]);
    await page.reload();
    await notes.locator(".split").waitFor();
  });

  inPage(
    "a click on a number makes an address that leads there",
    {},
    async (page) => {
      await visit(page, at("strange", "Change every kind"));
      const numbers = file(page, "src/pump.blood").locator(".numbers").first();
      await numbers.click({ position: { x: 20, y: 4.5 * 24 } });
      await page.waitForFunction(() => location.hash === "#src/pump.blood:R4");
      await numbers.click({
        position: { x: 20, y: 6.5 * 24 },
        modifiers: ["Shift"],
      });
      await page.waitForFunction(
        () => location.hash === "#src/pump.blood:R4-R6",
      );
      await page.reload();
      const marked = page.locator(".marked-lines");
      await marked.waitFor();
      assert.equal(await marked.evaluate((one) => one.offsetHeight), 3 * 24);
      await page.waitForFunction(
        () =>
          document.querySelector(".marked-lines").getBoundingClientRect().top <
          innerHeight,
      );
    },
  );

  inPage(
    "copied lines have no numbers or signs, and nothing doubled",
    {},
    async (page) => {
      await visit(page, at("strange", "Change every kind"));
      const copied = await page.evaluate(() => {
        const range = document.createRange();
        range.selectNodeContents(
          document.querySelector('[data-path="notes.txt"] .changed-lines'),
        );
        getSelection().removeAllRanges();
        getSelection().addRange(range);
        return getSelection().toString();
      });
      assert.equal(copied.trim(), "one\ntwo\nthree\n2\nthree");
    },
  );

  inPage("a large file waits for somebody who wants it", {}, async (page) => {
    await visit(page, at("strange", "Change every kind"));
    const table = file(page, "table.csv");
    await table.getByRole("button", { name: "Show the changes" }).click();
    await table.locator("pre ins").first().waitFor();
    assert.match(
      await table.locator("pre").last().textContent(),
      /1499;2247001/,
    );
  });

  inPage("j, k and f go from file to file", {}, async (page) => {
    await visit(page, at("strange", "Change every kind"));
    const here = () =>
      page.evaluate(
        () => document.activeElement?.closest(".diff-file")?.dataset.path,
      );
    await page.keyboard.press("j");
    assert.equal(await here(), "bin.dat");
    await page.keyboard.press("j");
    assert.equal(await here(), "caf\u00e9.txt");
    await page.keyboard.press("k");
    assert.equal(await here(), "bin.dat");
    await page.keyboard.press("f");
    await page.waitForFunction(
      () => document.activeElement?.getAttribute("role") === "combobox",
    );
    await page.keyboard.type("valve");
    await page.keyboard.press("Enter");
    await page.waitForFunction(
      () =>
        document.activeElement?.closest(".diff-file")?.dataset.path ===
        "src/valve.blood",
    );
    // Enter folds the file that has the focus.
    await page.keyboard.press("Enter");
    await file(page, "src/valve.blood")
      .locator("pre")
      .waitFor({ state: "detached" });
  });

  inPage("blanks are ignored when somebody asks for it", {}, async (page) => {
    await visit(page, at("strange", "Only blanks"));
    await file(page, "src/valve.blood").locator("pre ins").first().waitFor();
    await page.getByRole("button", { name: "Ignore spaces and tabs" }).click();
    await page.getByText("Only spaces or tabs changed.").waitFor();
    assert.match(page.url(), /\?w=1$/);
  });

  inPage(
    "a link leads to a file beyond the first thousand",
    {},
    async (page) => {
      await visit(page, `${at("strange", "Bring 1,200")}#many/39/file-999.txt`);
      const last = file(page, "many/39/file-999.txt");
      await last.locator("pre ins").waitFor();
      await page.waitForFunction(() => {
        const top = document
          .querySelector('[data-path="many/39/file-999.txt"]')
          ?.getBoundingClientRect().top;
        return top >= 0 && top < innerHeight;
      });
      // Going away from it is allowed: nothing pulls back to the file in the address.
      await page.waitForTimeout(300);
      await page.keyboard.press("k");
      await page.waitForTimeout(300);
      const top = () =>
        last.evaluate((element) => element.getBoundingClientRect().top);
      assert.ok((await top()) > 100, `it lies at ${await top()}`);
    },
  );

  inPage(
    "an image that never came is said to be missing, and its pointer is shown on request",
    {},
    async (page) => {
      await visit(page, at("pictures", "Draw it again"));
      const stored = file(page, "stored.png");
      await stored.scrollIntoViewIfNeeded();
      // Before and after, each with the size that its pointer names.
      const missing = stored.getByText("This server does not have the image.");
      await missing.nth(1).waitFor();
      for (const size of ["2.4 MB", "3.1 MB"])
        await stored.locator("figcaption", { hasText: size }).waitFor();
      assert.equal(await stored.locator("img").count(), 0);
      page.problems = page.problems.filter((it) => !/404/.test(it));
      await stored.getByRole("button", { name: "Show the pointer" }).click();
      await stored.locator("pre ins", { hasText: "size 3100000" }).waitFor();
    },
  );

  inPage(
    "images have their sizes, and only those near the screen are fetched",
    {},
    async (page) => {
      const asked = [];
      page.on(
        "request",
        (request) =>
          request.url().includes("/raw/") && asked.push(request.url()),
      );
      await visit(page, at("pictures", "Take 300"));
      await file(page, "shots/000.png")
        .getByText("Added, 96 \u00d7 64")
        .waitFor();
      assert.ok(
        asked.length < 40,
        `${asked.length} of 300 images were fetched`,
      );
      const top = () =>
        page.evaluate(
          () =>
            document
              .querySelector('[data-path="shots/001.png"]')
              .getBoundingClientRect().top,
        );
      const before = await top();
      await page.waitForTimeout(500);
      assert.equal(await top(), before);
    },
  );

  inPage(
    "two images can be laid over each other by keyboard",
    {},
    async (page) => {
      await visit(page, at("pictures", "Draw it again"));
      const circuit = file(page, "circuit.png");
      await circuit
        .getByRole("button", { name: "On top of each other" })
        .click();
      await circuit.getByRole("slider").focus();
      await page.keyboard.press("Home");
      assert.equal(
        await circuit
          .locator(".over img")
          .last()
          .evaluate((img) => getComputedStyle(img).opacity),
        "0",
      );
    },
  );
});

describe("what cannot be compared", () => {
  inPage("a commit of very many files says so", {}, async (page) => {
    await visit(page, at("too-large", "A million files"));
    await page.getByText("This changes too many files").waitFor();
  });

  inPage("a file with too long a path is counted", {}, async (page) => {
    await visit(page, at("too-large", "A path that is too long"));
    await page.getByText("1 more file changed").waitFor();
  });
});

describe("comparisons", { concurrency: 4 }, () => {
  inPage("both sides can be chosen and swapped", {}, async (page) => {
    await visit(page, "/ada/strange/compare/main...topic/ahead");
    assert.equal(await rows(page).count(), 3);
    await page.keyboard.press("e");
    await page.waitForFunction(
      () => document.activeElement?.getAttribute("role") === "combobox",
    );
    await page.keyboard.type("fix/two");
    await page.locator(".picker-choice", { hasText: "fix/two" }).waitFor();
    await page.waitForFunction(
      () => document.querySelectorAll(".picker-choice").length === 1,
    );
    await page.keyboard.press("Enter");
    await page.waitForURL(/compare\/main\.\.\.fix\/two$/);
    await page.getByText("has no commits that").waitFor();
    await page.keyboard.press("s");
    await page.waitForURL(/compare\/fix\/two\.\.\.main$/);
    await page.locator(".diff-file").first().waitFor();
  });

  inPage(
    "the two ends of histories that have nothing in common",
    {},
    async (page) => {
      await visit(page, "/ada/strange/compare/main...alone");
      await page.getByRole("link", { name: "Compare the two ends" }).click();
      await file(page, "alone.txt").locator("pre ins").waitFor();
    },
  );
});

// One after the other: they change what is there.
describe("branches and tags", () => {
  inPage(
    "a branch is made, renamed, deleted and brought back",
    {},
    async (page) => {
      await visit(page, "/ada/pictures/branches");
      await page.keyboard.press("n");
      await page.getByLabel("Name").fill("main");
      await page.keyboard.press("Enter");
      await page.getByText("There is a branch of this name already.").waitFor();
      await page.getByLabel("Name").fill("work/<b>new</b>");
      await page.keyboard.press("Enter");
      const branch = (name) =>
        page.locator(".ref-list > li", {
          has: page.getByText(name, { exact: true }),
        });
      const menu = async (name, action) => {
        await branch(name).getByRole("button", { name: /^More/ }).click();
        await page.getByRole("button", { name: action, exact: true }).click();
      };
      await branch("work/<b>new</b>").waitFor();
      await menu("work/<b>new</b>", "Rename");
      await page.getByLabel(/New name/).fill("work/renamed");
      await page.keyboard.press("Enter");
      await branch("work/renamed").waitFor();
      assert.equal(await page.locator("dialog").count(), 0);
      await menu("work/renamed", "Delete");
      await page.getByText("kept for 30 days").waitFor();
      await checkPage(page);
      await page.getByRole("button", { name: "Delete branch" }).click();
      await page.getByRole("button", { name: "Restore work/renamed" }).click();
      await branch("work/renamed")
        .getByRole("button", { name: /^More/ })
        .waitFor();
      // The number beside the tab follows.
      await page
        .locator(".tabs [aria-current] .count", { hasText: "2" })
        .waitFor();
      await menu("work/renamed", "Delete");
      await page.getByRole("button", { name: "Delete branch" }).click();
      await page
        .getByRole("button", { name: "Restore work/renamed" })
        .waitFor();
    },
  );

  inPage("the default branch cannot be deleted", {}, async (page) => {
    await visit(page, "/ada/strange/branches");
    await page.getByRole("button", { name: "More about main" }).click();
    await page.getByRole("button", { name: "Rename", exact: true }).waitFor();
    assert.equal(
      await page
        .getByRole("button", { name: "Delete", exact: true })
        .isVisible()
        .catch(() => false),
      false,
    );
  });

  inPage("a tag with a message is made and deleted", {}, async (page) => {
    await visit(page, "/ada/pictures/tags");
    await page.getByRole("button", { name: "New tag" }).click();
    await page.getByLabel("Name").fill("v1.0");
    await page
      .getByLabel("Message")
      .fill("The first\n<img src=x onerror=alert(1)>");
    await page.getByRole("button", { name: "Create tag" }).click();
    await page.getByText("<img src=x onerror=alert(1)>").waitFor();
    await page.getByRole("button", { name: "Download v1.0" }).click();
    assert.equal(
      await page.getByRole("link", { name: "As .tar.gz" }).getAttribute("href"),
      "/ada/pictures/archive/refs/tags/v1.0.tar.gz",
    );
    await page.keyboard.press("Escape");
    await page.getByRole("button", { name: "Delete v1.0" }).click();
    await page.getByRole("button", { name: "Delete tag" }).click();
    await page.getByText("There are no tags yet.").waitFor();
  });

  inPage(
    "who signed a commit, and why that is not certain",
    {},
    async (page) => {
      await visit(page, "/ada/signed/commits/branch/main");
      const signed = await rows(page).evaluateAll((all) =>
        all.map((row) => [
          row.querySelector(".commit-subject").textContent,
          row.querySelector(".commit-signed")?.textContent ?? "",
        ]),
      );
      // Only what is certain is said in a list, and always with the name.
      assert.deepEqual(signed, [
        ["Made in the browser", "Signed by this server"],
        ["Of a kind that is not checked", ""],
        ["Changed after it was signed", ""],
        ["With a key that nobody has here", ""],
        ["With the key of Bo", ""],
        ["Signed by Ada, written by Bo", "Signed by ada"],
        ["Begin without a signature", ""],
      ]);
      for (const [subject, words] of [
        ["Made in", "By this server, which made the commit"],
        ["Of a kind", "OpenPGP. Blood Source cannot check it"],
        ["Changed after", "SSH. It does not fit the commit"],
        ["With a key", "SSH. No account here has the key"],
        [
          "With the key",
          "SSH. Whoever has the key does not have the address of the committer",
        ],
        ["Signed by", "SSH, by a key of ada"],
      ]) {
        await visit(page, at("signed", subject));
        const fact = page.locator(".commit-facts dt", {
          hasText: /^Signature$/,
        });
        assert.equal(await fact.locator("+ dd").innerText(), words);
      }
      await visit(page, at("signed", "Begin"));
      assert.equal(
        await page.getByText("Signature", { exact: true }).count(),
        0,
      );
      await visit(page, "/ada/signed/pulls/1");
      await page
        .getByText(/main only takes signed commits\. This commit has no valid signature/)
        .waitFor();
    },
  );

  inPage(
    "410 branches in pages, and found by a part of the name",
    {},
    async (page) => {
      await visit(page, "/ada/long/branches");
      assert.equal(await page.locator(".ref-list > li").count(), 50);
      await page.getByRole("link", { name: "Next" }).click();
      await page.getByText("Page 2").waitFor();
      await page.getByRole("searchbox").fill("try/39");
      await page.waitForFunction(
        () => document.querySelectorAll(".ref-list > li").length === 10,
      );
      assert.match(page.url(), /\?q=try%2F39$/);
    },
  );

  inPage(
    "somebody who may only read sees nothing to change",
    { who: "bo" },
    async (page) => {
      await visit(page, "/ada/engine/branches");
      assert.equal(
        await page.getByRole("button", { name: "New branch" }).count(),
        0,
      );
      await page.keyboard.press("n");
      assert.equal(await page.locator("dialog").count(), 0);
    },
  );
});
