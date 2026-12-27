// The interface in a made-up language with accents, 40% longer, and once from right to left. It is
// built from the same source with the texts of `scripts/pack-i18n --made-up`; the server stays as it
// is, and only the files of the interface are replaced on the way.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { after, before, describe, it } from "node:test";
import { axePath, DESKTOP, launch, openTab, PHONE, visit } from "./browser.mjs";

const { address, people } = JSON.parse(process.env.EXAMPLE);
const BUILT = new URL("../../build/web-en-XA/", import.meta.url);
const TYPES = {
  js: "text/javascript",
  css: "text/css",
  html: "text/html",
  svg: "image/svg+xml",
  woff2: "font/woff2",
  webp: "image/webp",
};
let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

async function madeUp(options, path) {
  const page = await openTab(browser, { address, ...options });
  await page.route("**/*", async (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    if (pathname.startsWith("/assets/")) {
      const body = await readFile(new URL(`.${pathname}`, BUILT));
      const type = TYPES[pathname.split(".").at(-1)];
      return route.fulfill({ body, contentType: type });
    }
    if (request.resourceType() !== "document") return route.continue();
    // The headers of the server, with its policy. Those that name its own files would fetch them.
    const response = await route.fetch({ maxRedirects: 0 });
    const { link: _, ...headers } = response.headers();
    delete headers["content-length"];
    delete headers["content-encoding"];
    const body = await readFile(new URL("index.html", BUILT));
    return route.fulfill({ status: response.status(), headers, body });
  });
  await visit(page, path);
  return page;
}

const PAGES = [
  ["/", null],
  ["/", "ada"],
  ["/user/login", null],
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
  ["/admin/server", "ada"],
  ["/nobody/nothing", null],
];

for (const direction of ["ltr", "rtl"])
  describe(`a made-up language, ${direction}`, { concurrency: 6 }, () => {
    for (const [path, who] of PAGES)
      it(`${path}, ${who ?? "a stranger"}`, { timeout: 60_000 }, async () => {
        for (const size of [DESKTOP, PHONE]) {
          const page = await madeUp(
            { cookie: who && people[who].cookie, size },
            path,
          );
          try {
            if (direction === "rtl")
              await page.evaluate(() => (document.documentElement.dir = "rtl"));
            await page.waitForTimeout(100);
            const heading = await page.locator("main h1").first().innerText();
            assert.ok(heading.length > 0);
            assert.ok(
              await page.evaluate(
                () => document.documentElement.scrollWidth <= innerWidth,
              ),
              `wider than ${size.width} pixels`,
            );
            // A text inside a text was glued together, and one that is cut has lost its end.
            const said = await page.evaluate(() => [
              document.title,
              ...[...document.querySelectorAll("main *")].flatMap((element) => [
                element.getAttribute("aria-label") ?? "",
                element.getAttribute("title") ?? "",
              ]),
            ]);
            for (const words of said)
              assert.doesNotMatch(words, /\[[^\]]*\[/, "glued together");
            if (size === DESKTOP) {
              // The policy allows no script of ours, so it comes in by the browser's own way.
              await page.evaluate(await readFile(axePath, "utf8"));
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
            await page.context().close();
          }
        }
      });
  });
