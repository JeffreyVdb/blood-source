// Takes the pictures of README.md. Called by pictures.py with one argument of JSON.
import { mkdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { launch, openTab, visit } from "../../tests/web/browser.mjs";

const { address, cookie, out, root, review } = JSON.parse(process.argv[2]);
mkdirSync(out, { recursive: true });
const browser = await launch();

/** One page of the program, twice as sharp as its size. */
async function shoot(name, path, width, height) {
  const page = await openTab(browser, {
    address,
    cookie,
    size: { width, height },
  });
  const sharp = await page.context().newCDPSession(page);
  await sharp.send("Emulation.setDeviceMetricsOverride", {
    width,
    height,
    deviceScaleFactor: 2,
    mobile: false,
  });
  await visit(page, path);
  await page.waitForTimeout(400);
  await page.screenshot({ path: join(out, `${name}.png`) });
  if (page.problems.length) throw new Error(page.problems.join("\n"));
  await page.context().close();
}

try {
  await Promise.all([
    shoot("window", "/ada/tide/graph", 1040, 900),
    shoot("graph", "/ada/tide/graph", 1200, 760),
    shoot("code", "/ada/tide/src/branch/main/src/gauge.blood", 1200, 760),
    shoot("board", "/ada/tide/board", 1200, 780),
    shoot("review", review, 1200, 860),
    shoot("agent", "/user/settings/agents/mender", 1200, 760),
  ]);
  const page = await browser.newPage({
    viewport: { width: 1600, height: 800 },
    deviceScaleFactor: 1.5,
  });
  await page.goto(
    pathToFileURL(join(root, "design/readme/hero.html")).href,
  );
  await page.evaluate(
    (data) => (document.querySelector("#window").src = data),
    "data:image/png;base64," + readFileSync(join(out, "window.png"), "base64"),
  );
  await page.evaluate(() =>
    Promise.all([
      document.fonts.ready,
      ...[...document.images].map((i) => i.decode()),
    ]),
  );
  await page.screenshot({ path: join(out, "hero.png") });
} finally {
  await browser.close();
}
