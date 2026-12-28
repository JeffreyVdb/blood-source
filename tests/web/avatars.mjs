// Pictures of people, organisations and repositories in a real browser: choosing, seeing and removing them.
// tests/avatars/run.py has what the server does with them.
import assert from "node:assert/strict";
import { after, before, it } from "node:test";
import { crc32, deflateSync } from "node:zlib";
import { axeSource, DESKTOP, launch, openTab, PHONE, visit } from "./browser.mjs";

const { address, people } = JSON.parse(process.env.EXAMPLE);

let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

function inPage(name, who, run, options = DESKTOP) {
  it(name, { timeout: 60_000 }, async () => {
    const page = await openTab(browser, {
      address,
      cookie: people[who]?.cookie,
      ...options,
    });
    try {
      await run(page);
      assert.deepEqual(page.problems, []);
    } finally {
      await page.context().close();
    }
  });
}

function chunk(kind, data) {
  const body = Buffer.concat([Buffer.from(kind), data]);
  const [size, sum] = [Buffer.alloc(4), Buffer.alloc(4)];
  size.writeUInt32BE(data.length);
  sum.writeUInt32BE(crc32(body));
  return Buffer.concat([size, body, sum]);
}

/** A file with a picture of one colour, as Playwright takes it. */
function picture(width, height, colour) {
  const head = Buffer.alloc(13);
  head.writeUInt32BE(width, 0);
  head.writeUInt32BE(height, 4);
  head.set([8, 2], 8);
  const row = Buffer.concat([Buffer.alloc(1), Buffer.from(Array(width).fill(colour).flat())]);
  const buffer = Buffer.concat([
    Buffer.from("\x89PNG\r\n\x1a\n", "latin1"),
    chunk("IHDR", head),
    chunk("IDAT", deflateSync(Buffer.concat(Array(height).fill(row)))),
    chunk("IEND", Buffer.alloc(0)),
  ]);
  return { name: "me.png", mimeType: "image/png", buffer };
}

async function api(who, method, path, data) {
  const answer = await fetch(address + path, {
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

async function checkAxe(page) {
  await page.evaluate(axeSource);
  const found = await page.evaluate(() =>
    window.axe.run(document, { resultTypes: ["violations"] }),
  );
  assert.deepEqual(
    found.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" | ")}`),
    [],
  );
}

const chooser = (page) => page.locator("input[type=file]");
/** Waits until a picture is there, and not only its element. */
const shown = (page, where) =>
  page.waitForFunction(
    (where) => {
      const image = document.querySelector(where);
      return image?.complete && image.naturalWidth > 0;
    },
    where,
  );

inPage("somebody chooses a picture, others see it, and it goes again", "wim", async (page) => {
  await visit(page, "/user/settings");
  const part = page.locator("section", { has: page.getByRole("heading", { name: "Picture" }) });
  assert.equal(await part.getByRole("button", { name: "Remove the picture" }).count(), 0);

  await chooser(page).setInputFiles({ name: "a.svg", mimeType: "image/svg+xml", buffer: Buffer.from("<svg/>") });
  await part.getByText("No picture could be read from this file.").waitFor();
  // The refusal is an error in the console too.
  page.problems.length = 0;
  await chooser(page).setInputFiles({ name: "a.png", mimeType: "image/png", buffer: Buffer.alloc(10_000_001) });
  await part.getByText("This file is larger than 10 MB.").waitFor();

  await chooser(page).setInputFiles(picture(900, 500, [20, 90, 160]));
  await page.getByText("The picture was saved.").waitFor();
  await shown(page, "main .cell.large img");
  await shown(page, ".account-button .cell img");
  assert.equal(await part.locator(".error").count(), 0);
  await checkAxe(page);

  // Who only bears the name in a commit is somebody else.
  await api("wim", "POST", "/api/v1/user/repos", { name: "faces", private: false });
  await api("wim", "POST", "/api/v1/repos/wim/faces/contents/one", {
    content: "",
    message: "Add one",
    author: { name: "wim", email: "somebody@else.example" },
  });
  const other = await openTab(browser, { address, cookie: people.bo.cookie, ...DESKTOP });
  await visit(other, "/wim");
  await shown(other, ".profile .cell img");
  await visit(other, "/wim/faces/commits/branch/main");
  const cell = other.locator(".commit-row", { hasText: "Add one" }).locator(".cell");
  assert.equal(await cell.first().getAttribute("data-initials"), "W");
  assert.equal(await cell.locator("img").count(), 0);
  await other.context().close();

  await part.getByRole("button", { name: "Remove the picture" }).click();
  await page.getByText("The picture was removed.").waitFor();
  await page.waitForFunction(() => !document.querySelector(".cell img"));
  assert.equal(await part.getByRole("button", { name: "Remove the picture" }).count(), 0);
});

inPage("a repository has a picture on each of its pages", "ada", async (page) => {
  await visit(page, "/ada/workbench/settings");
  await chooser(page).setInputFiles(picture(300, 300, [30, 110, 60]));
  await page.getByText("The picture was saved.").waitFor();
  await shown(page, "main .repo-picture.large");
  await shown(page, ".repo-name .repo-picture");
  await checkAxe(page);
  await visit(page, "/ada/workbench/issues");
  await shown(page, ".repo-name .repo-picture");
  await visit(page, "/ada/workbench/settings");
  await page.getByRole("button", { name: "Remove the picture" }).click();
  await page.getByText("The picture was removed.").waitFor();
  assert.equal(await page.locator(".repo-picture").count(), 0);
});

inPage(
  "an organisation has one, on a phone",
  "ada",
  async (page) => {
    await visit(page, "/org/blood-bank/settings");
    await chooser(page).setInputFiles(picture(300, 300, [150, 60, 30]));
    await page.getByText("The picture was saved.").waitFor();
    await shown(page, "main .cell.large img");
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await checkAxe(page);
    await visit(page, "/blood-bank");
    await shown(page, ".profile .cell img");
  },
  PHONE,
);
