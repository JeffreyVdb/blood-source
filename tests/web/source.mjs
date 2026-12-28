// The pages that show files, on ada/showcase and its neighbours from source_example.py.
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
const SHOW = "/ada/showcase/src/branch/main";

let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

/** A test with a page of its own. Nothing may be complained about, come from elsewhere, or run. */
function inPage(name, options, run) {
  it(name, { timeout: 60_000 }, async () => {
    const { who, ...rest } = options;
    const page = await openTab(browser, {
      address,
      cookie: people[who]?.cookie,
      ...rest,
    });
    const strangers = [];
    page.on("request", (request) => {
      if (!request.url().startsWith(address)) strangers.push(request.url());
    });
    try {
      await run(page);
      assert.equal(await page.evaluate(() => window.hacked), undefined);
      assert.deepEqual(strangers, []);
      assert.deepEqual(page.problems, []);
    } finally {
      await page.context().close();
    }
  });
}

const path = (page) =>
  page.evaluate(() =>
    decodeURI(location.pathname + location.search + location.hash),
  );
const top = (locator) =>
  locator.evaluate((element) => element.getBoundingClientRect().top);

const LOOKS = [
  ["ada", "/ada/showcase"],
  ["ada", `${SHOW}/docs`],
  ["ada", `${SHOW}/strange`],
  ["ada", `${SHOW}/src/circuit.blood#L7-L9`],
  [undefined, `${SHOW}/docs/guide.md`],
  [undefined, `${SHOW}/README.md`],
  [undefined, `${SHOW}/art/plate.png`],
  [undefined, `${SHOW}/art/circuit.svg`],
  [undefined, `${SHOW}/art/circuit.svg?display=source`],
  [undefined, `${SHOW}/strange/empty`],
  [undefined, `${SHOW}/strange/binary.bin`],
  [undefined, `${SHOW}/strange/large.txt`],
  [undefined, `${SHOW}/links/guide`],
  [undefined, `${SHOW}/links/out`],
  [undefined, `${SHOW}/lib/pump`],
  [undefined, "/ada/showcase/blame/branch/main/src/circuit.blood"],
  [undefined, "/ada/showcase/licence"],
  ["bo", "/bo/patchwork"],
  [undefined, "/bo/patchwork/licence"],
  ["ada", "/ada/album"],
  [undefined, "/ada/album/src/branch/main/shots?display=pictures"],
  [undefined, "/ada/album/src/branch/main/photos/large.png"],
  ["ada", "/ada/seal/src/branch/feature/x/y/src/only_here.blood"],
];

describe("pages of files", { concurrency: 6 }, () => {
  let pool;
  before(() => (pool = contextPool(browser, { address })));
  after(() => pool.close());
  for (const [who, target] of LOOKS) {
    for (const [name, size] of [
      ["desktop", DESKTOP],
      ["phone", PHONE],
      ["a narrow phone", NARROW],
    ]) {
      const touch = size !== DESKTOP;
      it(`${target} on ${name}`, { timeout: 60_000 }, async () => {
        const page = await pool.open({
          cookie: people[who]?.cookie,
          size,
          touch,
        });
        const strangers = [];
        page.on("request", (request) => {
          if (!request.url().startsWith(address)) strangers.push(request.url());
        });
        try {
          await visit(page, target);
          const [inner, wide] = await page.evaluate(() => [
            innerWidth,
            document.documentElement.scrollWidth,
          ]);
          assert.ok(
            wide <= inner,
            `${wide} pixels wide in a window of ${inner}`,
          );
          await page.evaluate(axeSource);
          const found = await page.evaluate(() =>
            window.axe.run(document, { resultTypes: ["violations"] }),
          );
          const words = found.violations.map(
            (v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" | ")}`,
          );
          assert.deepEqual(words, []);
          assert.equal(await page.evaluate(() => window.hacked), undefined);
          assert.deepEqual(strangers, []);
          assert.deepEqual(page.problems, []);
        } finally {
          await page.close();
        }
      });
    }
  }
});

describe("README", { concurrency: 4 }, () => {
  inPage("shows below the files, with its pictures", {}, async (page) => {
    await visit(page, "/ada/showcase?patient=1");
    const readme = page.locator(".readme");
    await readme.scrollIntoViewIfNeeded();
    assert.ok((await top(readme)) > (await top(page.locator(".tree"))));
    const plate = readme.getByAltText("A plate");
    await plate.scrollIntoViewIfNeeded();
    await page.waitForFunction(() =>
      [...document.querySelectorAll(".rendered img")].every(
        (img) => img.loading === "lazy" && img.decoding === "async",
      ),
    );
    // Its place was kept before it came.
    assert.equal(await plate.getAttribute("width"), "640");
    await page.waitForFunction(
      () => document.querySelector('img[alt="A plate"]')?.naturalWidth === 640,
    );
    // The one that is not there says so.
    await readme
      .locator(".remote-image", { hasText: "can’t be shown" })
      .waitFor();
    assert.equal(await readme.locator("script, iframe, [onclick]").count(), 0);
  });

  inPage("has links that work without loading a page", {}, async (page) => {
    await visit(page, "/ada/showcase#set-up");
    const heading = page.locator("#user-content-set-up");
    await page.waitForFunction(() => scrollY > 0);
    assert.ok((await top(heading)) < 200, "a short address of a heading");
    await page.evaluate(() => (window.same = true));
    await page.getByRole("link", { name: "its second part" }).click();
    await page.locator("#user-content-second-part").waitFor();
    assert.equal(
      await path(page),
      `${SHOW}/docs/guide.md#user-content-second-part`,
    );
    await page.waitForFunction(
      () =>
        document
          .querySelector("#user-content-second-part")
          .getBoundingClientRect().bottom <= innerHeight,
    );
    await page.getByRole("link", { name: "the start" }).click();
    await page.locator("#user-content-showcase").waitFor();
    await page
      .locator('.rendered a[href="#user-content-fn-1"]')
      .first()
      .click();
    assert.match(await path(page), /#user-content-fn-1$/);
    assert.equal(await page.evaluate(() => window.same), true);
  });

  inPage("of a folder, and none where there is none", {}, async (page) => {
    await visit(page, `${SHOW}/docs`);
    await page
      .locator(".readme", { hasText: "The README of a folder" })
      .waitFor();
    await visit(page, `${SHOW}/src`);
    assert.equal(await page.locator(".readme").count(), 0);
  });

  inPage(
    "of a private repository has its pictures",
    { who: "ada" },
    async (page) => {
      await visit(page, "/ada/seal");
      await page.getByAltText("A plate").scrollIntoViewIfNeeded();
      await page.waitForFunction(
        () =>
          document.querySelector('img[alt="A plate"]')?.naturalWidth === 640,
      );
      const stranger = await fetch(
        `${address}/ada/seal/media/branch/main/art/plate.png`,
      );
      assert.equal(stranger.status, 404);
    },
  );

  inPage(
    "with many pictures loads few, and never a pointer",
    {},
    async (page) => {
      const asked = [];
      page.on("request", (request) => {
        if (request.url().includes("/media/")) asked.push(request.url());
      });
      await visit(page, "/ada/album");
      assert.ok(asked.length < 40, `${asked.length} pictures at once`);
      assert.ok(!asked.some((url) => url.endsWith("large.png")));
      const link = page.locator("a.remote-image");
      assert.match(
        await link.textContent(),
        /A large photo \(not on this server\)/,
      );
      // All places are kept: the end stays where it is while the pictures come.
      const end = page.locator("#user-content-the-end");
      const from = await end.evaluate(
        (e) => e.getBoundingClientRect().top + scrollY,
      );
      await end.scrollIntoViewIfNeeded();
      await page.waitForLoadState("networkidle");
      const to = await end.evaluate(
        (e) => e.getBoundingClientRect().top + scrollY,
      );
      assert.equal(Math.round(to), Math.round(from));
    },
  );
});

describe("raw files", { concurrency: 4 }, () => {
  it("never run on our address", { timeout: 60_000 }, async () => {
    const page = await openTab(browser, { address, cookie: people.ada.cookie });
    for (const [file, type] of [
      ["art/circuit.svg", "image/svg+xml"],
      ["strange/page.html", "text/plain; charset=utf-8"],
    ])
      for (const way of ["raw", "media"]) {
        const answer = await page.goto(`/ada/seal/${way}/branch/main/${file}`);
        assert.equal(answer.headers()["content-type"], type);
        assert.match(answer.headers()["content-security-policy"], /sandbox/);
        await page.waitForTimeout(200);
        const [ran, hacked, origin] = await page.evaluate(() => [
          document.documentElement.getAttribute("data-ran"),
          window.hacked,
          window.origin,
        ]);
        assert.deepEqual([ran, hacked, origin], [null, undefined, "null"]);
      }
    await page.context().close();
    // What only has the name of an image is not sent as one.
    const pointer = await fetch(
      `${address}/ada/album/media/branch/main/photos/large.png`,
    );
    assert.equal(
      pointer.headers.get("content-type"),
      "text/plain; charset=utf-8",
    );
  });
});

describe("a file", { concurrency: 4 }, () => {
  inPage("is chosen in the tree by keyboard alone", {}, async (page) => {
    await visit(page, `${SHOW}/src/circuit.blood`);
    const tree = page.getByRole("tree");
    const active = () =>
      tree.evaluate((it) =>
        document
          .getElementById(it.getAttribute("aria-activedescendant"))
          ?.textContent.trim(),
      );
    await tree.locator("[aria-current=page]").waitFor();
    assert.equal(await active(), "circuit.blood");
    await tree.focus();
    await page.keyboard.press("ArrowLeft");
    assert.equal(await active(), "src");
    await page.keyboard.press("ArrowLeft");
    assert.equal(await tree.getByText("long.blood").count(), 0);
    await page.keyboard.press("End");
    assert.equal(await active(), "README.md");
    await page.keyboard.type("do");
    assert.equal(await active(), "docs");
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("ArrowDown");
    assert.equal(await active(), "guide.md");
    await page.keyboard.press("Enter");
    await page.locator("#user-content-guide").waitFor();
    assert.equal(await path(page), `${SHOW}/docs/guide.md`);
    assert.equal(
      await page.evaluate(() => document.activeElement.getAttribute("role")),
      "tree",
    );
    // A directory with 1,200 files has only some lines in the page.
    await page.keyboard.type("te");
    await page.keyboard.press("ArrowRight");
    assert.ok((await tree.getByRole("treeitem").count()) < 80);
    await page.keyboard.press("End");
    assert.equal(await active(), "README.md");
  });

  inPage("remembers whether the tree is there", {}, async (page) => {
    await visit(page, `${SHOW}/src/circuit.blood`);
    await page.getByRole("tree").waitFor();
    await page.keyboard.press("f");
    await page.getByRole("tree").waitFor({ state: "detached" });
    await visit(page, `${SHOW}/docs/guide.md`);
    assert.equal(await page.getByRole("tree").count(), 0);
    await page.getByRole("button", { name: "Files", exact: true }).click();
    await page.getByRole("tree").waitFor();
  });

  inPage(
    "has the tree in a drawer on a phone",
    { size: PHONE, touch: true },
    async (page) => {
      await visit(page, `${SHOW}/src/circuit.blood`);
      assert.equal(await page.getByRole("tree").count(), 0);
      await page.getByRole("button", { name: "Files", exact: true }).tap();
      await page.getByRole("dialog").getByText("long.blood").tap();
      await page.waitForFunction(() =>
        location.pathname.endsWith("/long.blood"),
      );
      await page.getByRole("dialog").waitFor({ state: "detached" });
    },
  );

  inPage("keeps its lines in a permanent link", {}, async (page) => {
    await visit(page, `${SHOW}/src/circuit.blood#L7`);
    await page
      .locator(".numbers")
      .first()
      .click({ position: { x: 10, y: 24 * 8 + 5 }, modifiers: ["Shift"] });
    await page.keyboard.press("y");
    await page.waitForFunction(() =>
      location.pathname.includes("/src/commit/"),
    );
    assert.match(
      await path(page),
      /\/src\/commit\/[0-9a-f]{40}\/src\/circuit\.blood#L7-L9$/,
    );
    await page.keyboard.press("b");
    await page.locator(".piece").first().waitFor();
  });

  inPage("of 50,000 lines has its end within reach", {}, async (page) => {
    await visit(page, `${SHOW}/src/long.blood#L50000`);
    await page.waitForFunction(() => scrollY > 1_000_000);
    await page.waitForFunction(() => {
      const block = document.querySelector('.numbers[data-first="49901"]');
      return block.parentElement.querySelector("i") !== null;
    });
    assert.ok((await top(page.locator(".marked-lines"))) < 900);
  });

  inPage("is seen in two ways", {}, async (page) => {
    await visit(page, `${SHOW}/docs/guide.md`);
    await page.getByRole("link", { name: "Source", exact: true }).click();
    await page.locator(".lines").waitFor();
    await visit(page, `${SHOW}/docs/guide.md#L3`);
    await page.locator(".marked-lines").waitFor();
    await visit(page, `${SHOW}/art/circuit.svg`);
    await page.waitForFunction(
      () => document.querySelector(".picture img")?.naturalWidth === 320,
    );
  });

  inPage("is copied as it is", {}, async (page) => {
    await page
      .context()
      .grantPermissions(["clipboard-read", "clipboard-write"]);
    for (const [name, text] of [
      ["windows.ini", "[pump]\r\nlevel=3\r\n"],
      ["no-end.txt", "one\ntwo"],
    ]) {
      await visit(page, `${SHOW}/strange/${name}`);
      await page.getByRole("button", { name: "Copy the contents" }).click();
      await page.getByText("Copied").waitFor({ state: "attached" });
      assert.equal(
        await page.evaluate(() => navigator.clipboard.readText()),
        text,
      );
    }
  });

  inPage(
    "that the server does not have shows its pointer",
    {},
    async (page) => {
      await visit(page, "/ada/album/src/branch/main/photos/large.png");
      await page.getByText("The file itself is not on this server.").waitFor();
      await page.getByText("7.3 MB").waitFor();
      assert.equal(await page.locator(".picture img").count(), 0);
      assert.match(
        await page.locator(".lines").textContent(),
        /git-lfs\.github\.com/,
      );
    },
  );

  inPage(
    "with a name that is not UTF-8 opens from its folder",
    {},
    async (page) => {
      await visit(page, `${SHOW}/strange`);
      await page.locator('.tree a[href$="caf%E9.txt"]').click();
      await page.locator(".lines").waitFor();
      assert.match(
        await page.locator(".lines pre").first().textContent(),
        /name/,
      );
      const raw = await page
        .getByRole("link", { name: "Raw" })
        .getAttribute("href");
      assert.equal((await fetch(address + raw)).status, 200);
    },
  );
});

describe("another branch", { concurrency: 4 }, () => {
  const change = async (page, name) => {
    await page.keyboard.press("w");
    await page.getByRole("combobox").fill(name);
    await page
      .locator("[role=option][aria-selected=true]", { hasText: name })
      .waitFor();
    await page.keyboard.press("Enter");
  };
  for (const [repo, who] of [
    ["showcase", undefined],
    ["seal", "ada"],
  ]) {
    inPage(`keeps the path, in ${repo}`, { who }, async (page) => {
      await visit(page, `/ada/${repo}/src/branch/main/src/circuit.blood`);
      await change(page, "feature/x/y");
      await page.waitForFunction(() =>
        location.pathname.includes("/feature/x/y/"),
      );
      assert.equal(
        await path(page),
        `/ada/${repo}/src/branch/feature/x/y/src/circuit.blood`,
      );
      await visit(
        page,
        `/ada/${repo}/src/branch/feature/x/y/src/only_here.blood`,
      );
      await change(page, "v1.0.0");
      await page
        .getByText("only_here.blood does not exist at v1.0.0")
        .waitFor();
      assert.equal(await path(page), `/ada/${repo}/src/tag/v1.0.0`);
    });
  }
});

describe("blame", { concurrency: 4 }, () => {
  inPage(
    "leads to the commit, and to the file before it",
    { who: "ada" },
    async (page) => {
      await visit(page, "/ada/seal/blame/branch/main/src/circuit.blood");
      const commit = page
        .getByRole("link", { name: /Leave some room/ })
        .first();
      assert.match(
        await commit.getAttribute("href"),
        /^\/ada\/seal\/commit\/[0-9a-f]{64}$/,
      );
      await page
        .getByRole("link", { name: "Blame before this change, line 9" })
        .click();
      await page.waitForFunction(() =>
        location.pathname.endsWith("/src/old_name.blood"),
      );
      assert.match(await path(page), /#L9$/);
      await page.locator(".piece").first().waitFor();
    },
  );
});

describe("licences", { concurrency: 4 }, () => {
  inPage("are all named, and lead to what they mean", {}, async (page) => {
    await visit(page, "/bo/patchwork");
    await page.getByRole("link", { name: "Custom licence" }).waitFor();
    await page.getByRole("link", { name: "Licences: ISC, MIT" }).click();
    for (const title of ["Permitted", "Required", "Excluded"])
      await page.getByRole("heading", { name: title }).first().waitFor();
    await page.getByText("not legal advice").waitFor();
    await page.getByText("Ask Bo before you print a picture.").waitFor();
  });
  inPage(
    "that are missing are only said to those who can add one",
    { who: "ada" },
    async (page) => {
      await visit(page, "/ada/album");
      await page.getByText("No licence").waitFor();
    },
  );
  inPage("and to nobody else", {}, async (page) => {
    await visit(page, "/ada/album");
    assert.equal(await page.getByText("No licence").count(), 0);
  });
});

describe("a long directory", { concurrency: 4 }, () => {
  inPage("is there as a whole after a moment", {}, async (page) => {
    await visit(page, `${SHOW}/tests`);
    await page.waitForFunction(
      () => document.querySelectorAll(".tree tbody tr").length === 1201,
    );
    await page
      .getByRole("link", { name: "t1199-gauge.blood" })
      .scrollIntoViewIfNeeded();
  });
});
