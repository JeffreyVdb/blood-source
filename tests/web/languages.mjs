// The interface in a made-up language with accents, 40% longer, and once from right to left. It is
// built from the same source with the texts of `scripts/pack-i18n --made-up`; the server stays as it
// is, and only the files of the interface are replaced on the way.
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { after, before, describe, it } from "node:test";
import { fileURLToPath } from "node:url";
import {
  axeSource,
  contextPool,
  DESKTOP,
  launch,
  openTab,
  PHONE,
  visit,
} from "./browser.mjs";
import { findGlued } from "./glued.mjs";

const { address, people } = JSON.parse(process.env.EXAMPLE);
const BUILT = fileURLToPath(new URL("../../build/web-en-XA/", import.meta.url));
const TYPES = {
  js: "text/javascript",
  css: "text/css",
  html: "text/html",
  svg: "image/svg+xml",
  woff2: "font/woff2",
  webp: "image/webp",
};
const ASSETS = new Map();
for (const entry of readdirSync(BUILT, {
  recursive: true,
  withFileTypes: true,
})) {
  if (!entry.isFile()) continue;
  const full = join(entry.parentPath, entry.name);
  const pathname = "/" + relative(BUILT, full).replaceAll("\\", "/");
  ASSETS.set(pathname, {
    body: readFileSync(full),
    type: TYPES[pathname.split(".").at(-1)],
  });
}

let browser;
let pool;
before(async () => {
  browser = await launch();
  pool = contextPool(browser, {
    address,
    setup: async (context) => {
      await context.route("**/*", async (route) => {
        const request = route.request();
        const { pathname } = new URL(request.url());
        if (pathname.startsWith("/assets/")) {
          const asset = ASSETS.get(pathname);
          return route.fulfill({
            body: asset.body,
            contentType: asset.type,
            headers: {
              "cache-control": "public, max-age=31536000, immutable",
            },
          });
        }
        if (request.resourceType() !== "document") return route.continue();
        // The headers of the server, with its policy. Those that name its own files would fetch them.
        const response = await route.fetch({ maxRedirects: 0 });
        const { link: _, ...headers } = response.headers();
        delete headers["content-length"];
        delete headers["content-encoding"];
        return route.fulfill({
          status: response.status(),
          headers,
          body: ASSETS.get("/index.html").body,
        });
      });
    },
  });
});
after(async () => {
  await pool.close();
  await browser.close();
});

async function madeUp(options, path) {
  const page = await pool.open(options);
  // This server has accounts. With a code in the address, the page is that of one without.
  if (path.includes("#"))
    await page.route("**/api/blood-source/v1/setup", (route) =>
      route.fulfill({ json: { open: true } }),
    );
  await visit(page, path);
  return page;
}

const PAGES = [
  ["/", null],
  ["/", "ada"],
  ["/user/login", null],
  ["/setup", null],
  ["/setup#CODE", null],
  ["/explore/repos", null],
  ["/explore/users", null],
  ["/ada", "ada"],
  ["/blood-bank", "ada"],
  ["/repo/create", "ada"],
  ["/org/create", "ada"],
  ["/org/blood-bank/settings", "ada"],
  ["/ada/engine", "ada"],
  ["/ada/workbench", "ada"],
  ["/ada/engine/licence", null],
  ["/ada/engine/src/branch/main/src", null],
  ["/ada/engine/src/branch/main/Makefile", null],
  ["/ada/engine/blame/branch/main/Makefile", null],
  ["/ada/engine/commits/branch/main", null],
  ["/ada/engine/commits/branch/main/README.md", null],
  ["/ada/engine/graph", null],
  ["/ada/engine/commit/main", null],
  ["/ada/engine/compare/main...v0.1.0", null],
  ["/ada/engine/branches", "ada"],
  ["/ada/engine/tags", "ada"],
  ["/ada/engine/wiki", "ada"],
  ["/ada/engine/wiki/Home?action=_edit", "ada"],
  ["/ada/engine/settings/wiki", "ada"],
  ["/ada/engine/settings", "ada"],
  ["/ada/engine/settings/people", "ada"],
  ["/ada/engine/settings/danger", "ada"],
  ["/user/settings/profile", "ada"],
  ["/user/settings/emails", "ada"],
  ["/user/settings/sign-in", "ada"],
  ["/user/settings/keys", "ada"],
  ["/user/settings/tokens", "ada"],
  ["/user/settings/agents", "ada"],
  ["/user/settings/deleted", "ada"],
  ["/admin", "ada"],
  ["/admin/invitations", "ada"],
  ["/admin/repositories", "ada"],
  ["/admin/tasks", "ada"],
  ["/admin/server", "ada"],
  ["/nobody/nothing", null],
  // With a day of the heat map open.
  ["/finn", null, "[role=gridcell].flow-5", ".heat-day a"],
];

for (const direction of ["ltr", "rtl"])
  describe(`a made-up language, ${direction}`, { concurrency: 6 }, () => {
    for (const [path, who, press, opened] of PAGES)
      it(`${path}, ${who ?? "a stranger"}`, { timeout: 60_000 }, async () => {
        for (const size of [DESKTOP, PHONE]) {
          const page = await madeUp(
            { cookie: who && people[who].cookie, size },
            path,
          );
          try {
            if (direction === "rtl")
              await page.evaluate(() => (document.documentElement.dir = "rtl"));
            if (press) {
              await page.locator(press).last().click();
              await page.locator(opened).first().waitFor();
            }
            if (direction === "rtl" || press)
              await page.evaluate(
                () =>
                  new Promise((resolve) =>
                    requestAnimationFrame(() => requestAnimationFrame(resolve)),
                  ),
              );
            const heading = await page.locator("main h1").first().innerText();
            assert.ok(heading.length > 0);
            assert.ok(
              await page.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth,
              ),
              `wider than ${size.width} pixels`,
            );
            assert.deepEqual(await page.evaluate(findGlued), []);
            if (size === DESKTOP) {
              // The policy allows no script of ours, so it comes in by the browser's own way.
              await page.evaluate(axeSource);
              const wrong = await page.evaluate(async () => {
                const said = await window.axe.run(document, {
                  resultTypes: ["violations"],
                });
                return said.violations.map(
                  ({ id, nodes }) => `${id}: ${nodes[0].html}`,
                );
              });
              assert.deepEqual(wrong, []);
            }
            assert.deepEqual(page.problems, []);
          } finally {
            await page.close();
          }
        }
      });
  });

describe("sentences made of pieces", () => {
  const FINE = [
    "<p>[Àĺĺ öƒ îţ. ~~~] [Ñöñé öƒ îţ. ~~~]</p>",
    "<p>[Séé <a href='/'>ţĥé ĺîñķ</a> ƒöŕ <b>3</b> ţĥîñĝš ~~~~~]</p>",
    "<p><button>[Šàṽé ~~]</button> <button>[Çàñçéĺ ~~~]</button></p>",
    "<dl><dt>[Šîžé ~~]</dt><dd>[Éɱþţý ~~]</dd></dl>",
    "<p>[Ĺàšţ çöɱɱîţ ~~~~] <code>[a] [b</code></p>",
  ];
  const GLUED = [
    ["<p>[Ţĥéŕé àŕé ~~~~] [3 ƒîĺéš ~~~]</p>", /^two texts in one line/],
    [
      "<p><b>[3 ƒîĺéš ~~~]</b>, <i>[2 ţàĝš ~~]</i></p>",
      /^two texts in one line/,
    ],
    ["<p>[Ţĥéŕé àŕé [3 ƒîĺéš ~~~] ĥéŕé ~~~]</p>", /^a text in a text/],
    ["<p>[Ţĥéŕé àŕé</p>", /^a text without its end/],
    ["<p>[Ţĥéŕé àŕé</p><p>[Šàṽé ~~]</p>", /without its end/],
    ["<p title='[Ţĥéŕé àŕé'></p>", /^a text without its end/],
    ["<p>àŕé ţĥéŕé ~~~]</p>", /^a text without its beginning/],
  ];
  it("are found, and others are not", { timeout: 60_000 }, async () => {
    const page = await openTab(browser, { address });
    const findIn = async (html) => {
      await page.setContent(`<title>[Ţîţĺé ~~]</title>${html}`);
      return page.evaluate(findGlued);
    };
    try {
      for (const html of FINE) assert.deepEqual(await findIn(html), [], html);
      for (const [html, what] of GLUED)
        assert.match((await findIn(html))[0] ?? "", what, html);
    } finally {
      await page.context().close();
    }
  });
});
