// The board of a repository in a real browser: with the pointer, with a finger, with keys, and with two
// people at once. board.py has the repositories; each test that moves something has its own.
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { after, before, describe, it } from "node:test";
import { axePath, DESKTOP, launch, openTab, PHONE, visit } from "./browser.mjs";

const { address, people } = JSON.parse(process.env.EXAMPLE);
const NARROW = { width: 360, height: 640 };
const NARROWEST = { width: 320, height: 640 };
const axe = await readFile(axePath, "utf8");

let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

function inPages(name, options, run) {
  it(name, { timeout: 60_000 }, async () => {
    const pages = await Promise.all(
      options.map(({ who = "ada", ...rest }) =>
        openTab(browser, { address, cookie: people[who]?.cookie, ...rest }),
      ),
    );
    try {
      for (const page of pages)
        page.on("dialog", (d) => page.problems.push(`dialog: ${d.message()}`));
      await run(...pages);
      for (const page of pages) assert.deepEqual(page.problems, []);
    } finally {
      await Promise.all(pages.map((page) => page.context().close()));
    }
  });
}
const inPage = (name, options, run) => inPages(name, [options], run);

async function checkAxe(page) {
  await page.evaluate(axe);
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

/** What the server says, as { "To do": [1, 2] }. */
async function onServer(name) {
  const answer = await fetch(
    `${address}/api/blood-source/v1/repos/ada/${name}/board?limit=100`,
    { headers: { Authorization: `token ${people.ada.token}` } },
  );
  assert.equal(answer.status, 200);
  const { columns } = await answer.json();
  return Object.fromEntries(
    columns.map((c) => [c.name, c.cards.map((card) => card.number)]),
  );
}
/** The same as the page shows it. */
const onScreen = (page) =>
  page.evaluate(() =>
    Object.fromEntries(
      [...document.querySelectorAll(".column:not(.off)")].map((column) => [
        column.querySelector("h2").textContent,
        [...column.querySelectorAll("[data-card]")].map((card) =>
          Number(card.dataset.card),
        ),
      ]),
    ),
  );
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** Waits until `ask` answers `wanted`, and says how it differs if it never does. */
async function until(ask, wanted, ms = 8_000) {
  const end = Date.now() + ms;
  let now;
  do {
    now = await ask();
    if (same(now, wanted)) return;
    await new Promise((done) => setTimeout(done, 40));
  } while (Date.now() < end);
  assert.deepEqual(now, wanted);
}
/** The page shows this and the server has it. */
async function settles(page, name, wanted) {
  await until(() => onScreen(page), wanted);
  await until(() => onServer(name), wanted);
}

const card = (page, number) => page.locator(`.board [data-card="${number}"]`);
const column = (page, name) => page.getByRole("region", { name, exact: true });
const button = (page, name) => page.getByRole("button", { name, exact: true });
const news = (page) => page.locator("[aria-live=assertive]").textContent();
const focused = (page) =>
  page.evaluate(() => document.activeElement?.dataset.card ?? null);
const middle = async (locator) => {
  const box = await locator.boundingBox();
  return { x: box.x + box.width / 2, y: box.y + box.height / 2, box };
};

/** Takes something with the mouse and brings it over a point, without letting go. */
async function drag(page, what, to) {
  const from = await middle(what);
  await page.mouse.move(from.x, from.y);
  await page.mouse.down();
  await page.mouse.move(from.x + 8, from.y + 8);
  await page.mouse.move(to.x, to.y, { steps: 10 });
}

const START = { "To do": [1, 2, 3, 4, 5], Doing: [6], Done: [] };

describe("The board", { concurrency: 6 }, () => {
  inPage("is part of a repository", {}, async (page) => {
    await visit(page, "/ada/engine-room");
    await page.getByRole("link", { name: "Board", exact: true }).click();
    await page.waitForURL("**/ada/engine-room/board");
    await card(page, 7).waitFor();
    assert.equal(await page.title(), "Board, ada/engine-room: Blood Source");
    await page.goto("/ada/engine-room/projects/3");
    await page.waitForURL("**/ada/engine-room/board");
    await card(page, 7).waitFor();

    const doing = column(page, "In progress");
    await doing.getByText("1 card over the limit of 3").waitFor();
    assert.equal(
      await card(page, 16).getByRole("link").getAttribute("href"),
      "/ada/engine-room/pulls/16",
    );
    assert.equal(
      await card(page, 7).getByRole("link").getAttribute("href"),
      "/ada/engine-room/issues/7",
    );
    await checkAxe(page);
    // The same colours on the dark ground.
    await page.evaluate(() => document.body.classList.add("on-clot"));
    await checkAxe(page);
  });

  inPage("moves cards with the mouse", {}, async (page) => {
    await visit(page, "/ada/drag/board");
    await until(() => onScreen(page), START);

    // Between two others in the same column.
    const third = await middle(card(page, 3));
    await drag(page, card(page, 1), { x: third.x, y: third.y + 12 });
    assert.equal(await page.locator(".by-pointer").count(), 1);
    assert.equal(await page.locator("body > .dragged").count(), 1);
    await page.mouse.up();
    await settles(page, "drag", { ...START, "To do": [2, 3, 1, 4, 5] });
    assert.equal(await page.locator(".dragged").count(), 0);

    // Escape takes it back, and the server hears nothing.
    await drag(page, card(page, 4), await middle(card(page, 6)));
    await page.keyboard.press("Escape");
    await page.mouse.up();
    await settles(page, "drag", { ...START, "To do": [2, 3, 1, 4, 5] });

    // Over the column for what is done it says so before it happens.
    const done = await middle(column(page, "Done"));
    await drag(page, card(page, 4), done);
    await page.getByText("Closes the issue", { exact: true }).waitFor();
    await page.locator(".column-note.now").waitFor();
    await page.mouse.up();
    const after = { "To do": [2, 3, 1, 5], Doing: [6], Done: [4] };
    await settles(page, "drag", after);
    await card(page, 4).getByText("Closed").waitFor({ state: "attached" });

    // From "Not on the board", and back to it.
    await drag(page, card(page, 8), await middle(column(page, "Doing")));
    await page.mouse.up();
    await until(async () => (await onServer("drag")).Doing.toSorted(), [6, 8]);
    await column(page, "Doing").getByText("2 / 2").waitFor();
    await drag(page, card(page, 8), await middle(card(page, 7)));
    await page.mouse.up();
    await settles(page, "drag", after);

    // A click on a title opens the issue: it is no dragging.
    await card(page, 5).getByRole("link").click();
    await page.waitForURL("**/ada/drag/issues/5");
  });

  inPage(
    "moves cards with a finger that rests first",
    { size: PHONE, touch: true },
    async (page) => {
      await visit(page, "/ada/touch/board");
      const cdp = await page.context().newCDPSession(page);
      const touch = (type, at) =>
        cdp.send("Input.dispatchTouchEvent", {
          type,
          touchPoints: at ? [{ x: at.x, y: at.y }] : [],
        });
      const go = async (from, to) => {
        for (let n = 1; n <= 8; n++)
          await touch("touchMove", {
            x: from.x + ((to.x - from.x) * n) / 8,
            y: from.y + ((to.y - from.y) * n) / 8,
          });
      };
      const [first, third] = [
        await middle(card(page, 1)),
        await middle(card(page, 3)),
      ];
      // At once it scrolls, and nothing is picked up.
      await touch("touchStart", third);
      await go(third, first);
      assert.equal(await page.locator(".dragged").count(), 0);
      await touch("touchEnd");
      assert.deepEqual(await onScreen(page), START);

      await page.evaluate(() =>
        document
          .querySelectorAll(".column-cards, .board")
          .forEach((one) => one.scrollTo(0, 0)),
      );
      const [from, to] = [
        await middle(card(page, 1)),
        await middle(card(page, 3)),
      ];
      await touch("touchStart", from);
      await page.locator("body > .dragged").waitFor();
      await go(from, { x: to.x, y: to.y + 12 });
      await touch("touchEnd");
      await settles(page, "touch", { ...START, "To do": [2, 3, 1, 4, 5] });
    },
  );

  inPage("does everything with keys, and says it", {}, async (page) => {
    await visit(page, "/ada/keys/board");
    // One stop for the Tab key in each column.
    assert.equal(await page.locator('.card[tabindex="0"]').count(), 3);
    await card(page, 1).focus();
    await page.keyboard.press("ArrowDown");
    assert.equal(await focused(page), "2");
    await page.keyboard.press("ArrowRight");
    assert.equal(await focused(page), "6");
    await page.keyboard.press("ArrowLeft");
    await page.keyboard.press("Home");
    assert.equal(await focused(page), "1");

    await page.keyboard.press("Space");
    assert.match(
      await news(page),
      /^You picked up card #1\. It is card 1 of 5 in To do\. /,
    );
    await checkAxe(page);
    await page.keyboard.press("ArrowDown");
    assert.equal(await news(page), "It is card 2 of 5 in To do.");
    assert.equal(await focused(page), "1");
    await page.keyboard.press("ArrowRight");
    assert.equal(await news(page), "It is card 2 of 2 in Doing.");
    assert.equal(await focused(page), "1");
    await page.keyboard.press("Space");
    assert.equal(await news(page), "Card #1 is now card 2 of 2 in Doing.");
    await settles(page, "keys", {
      "To do": [2, 3, 4, 5],
      Doing: [6, 1],
      Done: [],
    });
    assert.equal(await focused(page), "1");

    // Cancelled, it is where it was, and so is the focus.
    await page.keyboard.press("Space");
    await page.keyboard.press("ArrowRight");
    assert.equal(
      await news(page),
      "It is card 1 of 1 in Done. Putting it down here closes the issue.",
    );
    await page.keyboard.press("Escape");
    assert.equal(await news(page), "Cancelled. Card #1 is back in Doing.");
    assert.equal(await focused(page), "1");

    await page.keyboard.press("Space");
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("Enter");
    assert.equal(
      await news(page),
      "Card #1 is now card 1 of 1 in Done, and its issue is closed.",
    );
    await settles(page, "keys", {
      "To do": [2, 3, 4, 5],
      Doing: [6],
      Done: [1],
    });
    assert.equal(await focused(page), "1");

    // Going elsewhere puts it back.
    await card(page, 2).focus();
    await page.keyboard.press("Space");
    await page.keyboard.press("End");
    await page.keyboard.press("Tab");
    await settles(page, "keys", {
      "To do": [2, 3, 4, 5],
      Doing: [6],
      Done: [1],
    });
    assert.equal(await page.locator(".held").count(), 0);

    await card(page, 3).focus();
    await page.keyboard.press("Enter");
    await page.waitForURL("**/ada/keys/issues/3");
  });

  inPage("moves cards with a menu", {}, async (page) => {
    await visit(page, "/ada/menu/board");
    const field = (name) => page.getByRole("combobox", { name, exact: true });
    await button(page, "Move #1 to…").click();
    await checkAxe(page);
    await field("Place").selectOption({ label: "Below #3: Task 3" });
    await button(page, "Move").click();
    await settles(page, "menu", { ...START, "To do": [2, 3, 1, 4, 5] });
    await until(
      () => page.evaluate(() => document.activeElement.ariaLabel),
      "Move #1 to…",
    );

    await button(page, "Move #2 to…").click();
    await field("Column").selectOption({ label: "Done" });
    await page.getByText("Moving the card there closes the issue.").waitFor();
    await button(page, "Move").click();
    await settles(page, "menu", {
      "To do": [3, 1, 4, 5],
      Doing: [6],
      Done: [2],
    });
    await until(
      () => page.evaluate(() => document.activeElement.ariaLabel),
      "Move #2 to…",
    );

    await button(page, "Move #6 to…").click();
    await field("Column").selectOption({ label: "Not on the board" });
    await button(page, "Move").click();
    await settles(page, "menu", {
      "To do": [3, 1, 4, 5],
      Doing: [],
      Done: [2],
    });
    await column(page, "Not on the board").locator('[data-card="6"]').waitFor();
  });

  inPages(
    "keeps one order for two people who move cards at once",
    [{}, { who: "bo" }],
    async (ada, bo) => {
      const [here, there] = [ada, bo];
      await Promise.all([ada, bo].map((p) => visit(p, "/ada/together/board")));
      const byKeys = async (page, number, keys) => {
        await card(page, number).focus();
        await page.keyboard.press("Space");
        for (const key of keys) await page.keyboard.press(key);
        await page.keyboard.press("Space");
      };
      for (let round = 0; round < 4; round++) {
        await Promise.all([
          byKeys(here, 1 + round, ["ArrowRight", "Home"]),
          byKeys(there, 9 - round, ["Home"]),
        ]);
        await byKeys(there, 5, ["ArrowDown"]);
      }
      // Both take the same card.
      await Promise.all([byKeys(here, 5, ["End"]), byKeys(there, 5, ["Home"])]);
      const all = (board) =>
        Object.values(board)
          .flat()
          .toSorted((a, b) => a - b);
      // Whoever looks again sees what the other one did.
      const looked = async () => {
        for (const page of [here, there])
          await page.evaluate(() => window.dispatchEvent(new Event("focus")));
        const [a, b, server] = await Promise.all([
          onScreen(here),
          onScreen(there),
          onServer("together"),
        ]);
        return same(a, server) && same(b, server);
      };
      await until(looked, true, 15_000);
      const end = await onServer("together");
      assert.deepEqual(all(end), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
      assert.deepEqual(end.Doing.toSorted(), [1, 10, 2, 3, 4]);

      // What bo does appears here while a card is in the hand, which stays there with the focus.
      await card(here, 5).focus();
      await here.keyboard.press("Space");
      await byKeys(there, 10, ["ArrowRight"]);
      await until(async () => (await onServer("together")).Done, [10]);
      await until(async () => {
        await here.evaluate(() => window.dispatchEvent(new Event("focus")));
        return (await onScreen(here)).Done;
      }, [10]);
      assert.equal(await focused(here), "5");
      assert.equal(await here.locator(".by-keys").count(), 1);
      await here.keyboard.press("Escape");
    },
  );

  inPage("puts a card back when the server refuses", {}, async (page) => {
    await visit(page, "/ada/refused/board");
    await page.route("**/board/cards/*", (route) =>
      route.fulfill({
        status: 409,
        json: { code: "example", message: "The example says no." },
      }),
    );
    await card(page, 1).focus();
    await page.keyboard.press("Space");
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("Space");
    const alert = page
      .getByRole("alert")
      .filter({ hasText: "Card #1 went back" });
    await alert.waitFor();
    assert.match(await alert.textContent(), /The example says no\./);
    await settles(page, "refused", START);
    assert.equal(await focused(page), "1");
    await checkAxe(page);
    await alert.getByRole("button", { name: "Close" }).click();
    await alert.waitFor({ state: "detached" });

    // A server that is not there. The board stays, and the card goes back.
    await page.unroute("**/board/cards/*");
    await page.route("**/api/**", (route) => route.abort());
    await card(page, 2).focus();
    await page.keyboard.press("Space");
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("Space");
    await page
      .getByRole("alert")
      .filter({ hasText: "Card #2 went back" })
      .waitFor();
    assert.deepEqual(await onScreen(page), START);
    await page.unroute("**/api/**");
    page.problems = page.problems.filter((p) => !p.includes("ERR_FAILED"));
    await card(page, 2).focus();
    await page.keyboard.press("Space");
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("Space");
    await settles(page, "refused", {
      "To do": [1, 3, 4, 5],
      Doing: [6, 2],
      Done: [],
    });
  });

  inPage("shows a move at once on a slow network", {}, async (page) => {
    await visit(page, "/ada/slow/board");
    // Nothing arrives before this test has looked, however long that takes.
    let arrive;
    const held = new Promise((done) => (arrive = done));
    await page.route("**/board/cards/*", async (route) => {
      await held;
      await route.continue();
    });
    for (const number of [1, 2]) {
      await card(page, number).focus();
      await page.keyboard.press("Space");
      await page.keyboard.press("ArrowRight");
      await page.keyboard.press("Home");
      await page.keyboard.press("Space");
    }
    const wanted = { "To do": [3, 4, 5], Doing: [2, 1, 6], Done: [] };
    assert.deepEqual(await onScreen(page), wanted);
    assert.deepEqual((await onServer("slow")).Doing, [6]);
    arrive();
    await settles(page, "slow", wanted);
  });

  inPage("finds what is not on the board", {}, async (page) => {
    await visit(page, "/ada/engine-room/board");
    const off = column(page, "Not on the board");
    const cards = () => off.locator("[data-card]").count();
    await until(cards, 4);
    await off.getByRole("searchbox").fill("alarm");
    await until(cards, 1);
    await off.getByRole("searchbox").fill("nothing like this");
    await off.getByText("Nothing here matches “nothing like this”.").waitFor();
    await button(page, "Merge requests").click();
    await off.getByRole("searchbox").fill("");
    await off.getByText("Every open merge request is on the board.").waitFor();
    await button(page, "Hide what is not on the board").click();
    await off.waitFor({ state: "detached" });
  });

  inPage("adds, changes, orders and deletes columns", {}, async (page) => {
    await visit(page, "/ada/columns/board");
    const names = async () => Object.keys(await onScreen(page));
    const onServerToo = async (wanted) => {
      await until(names, wanted);
      await until(async () => Object.keys(await onServer("columns")), wanted);
    };
    const dialog = page.getByRole("dialog");
    await button(page, "Add a column").click();
    await dialog.getByRole("button", { name: "Add", exact: true }).click();
    await dialog.getByText("Enter a name.").waitFor();
    await dialog.getByLabel("Name").fill("Review");
    await dialog.getByLabel("Teal").check();
    await dialog.getByLabel("Card limit").fill("many");
    await dialog.getByRole("button", { name: "Add", exact: true }).click();
    await dialog.getByText("Enter a whole number").waitFor();
    await checkAxe(page);
    await dialog.getByLabel("Card limit").fill("4");
    await dialog.getByRole("button", { name: "Add", exact: true }).click();
    await onServerToo(["To do", "Doing", "Done", "Review"]);
    await column(page, "Review").getByText("0 / 4").waitFor();

    // With the menu, and by its head with the mouse.
    const menu = async (name, choice) => {
      await button(page, `Options for column ${name}`).click();
      await button(page, choice).click();
    };
    await menu("Review", "Move one place back");
    await onServerToo(["To do", "Doing", "Review", "Done"]);
    const first = await middle(column(page, "To do").locator("h2"));
    await drag(page, column(page, "Review").locator("h2"), {
      x: first.x - 10,
      y: first.y,
    });
    await page.mouse.up();
    await onServerToo(["Review", "To do", "Doing", "Done"]);

    await menu("Review", "Edit column");
    await dialog.getByLabel("Name").fill("Look at it");
    await dialog.getByLabel("This column is for finished work").check();
    await dialog.getByRole("button", { name: "Save" }).click();
    await onServerToo(["Look at it", "To do", "Doing", "Done"]);
    // Only one is for what is done.
    await column(page, "Look at it")
      .getByText("An issue you move here is closed.")
      .waitFor();
    assert.equal(
      await page.getByText("An issue you move here is closed.").count(),
      1,
    );

    await menu("To do", "Delete column…");
    await dialog.getByText("Its 5 cards are kept").waitFor();
    assert.equal(
      await dialog.locator("select option:checked").textContent(),
      "Doing",
    );
    await dialog.getByRole("combobox").selectOption({ label: "Look at it" });
    await dialog
      .getByText("the open issues among these cards are closed")
      .waitFor();
    await dialog.getByRole("combobox").selectOption({ label: "Doing" });
    await dialog.getByRole("button", { name: "Delete column" }).click();
    await settles(page, "columns", {
      "Look at it": [],
      Doing: [6, 1, 2, 3, 4, 5],
      Done: [],
    });
    // The focus moves once the server has answered, a moment after the column is gone.
    await until(
      () => page.evaluate(() => document.activeElement.textContent),
      "Doing",
    );
  });

  for (const who of ["cleo", "nobody"])
    inPage(`is calm for ${who}, who may only read`, { who }, async (page) => {
      await visit(page, "/ada/engine-room/board");
      await card(page, 7).waitFor();
      assert.equal(
        await page.locator(".card-move, .card-grip, .column-menu").count(),
        0,
      );
      assert.equal(await button(page, "Add a column").count(), 0);
      const start = await onScreen(page);
      await drag(page, card(page, 7), await middle(card(page, 1)));
      assert.equal(await page.locator(".dragged, .held").count(), 0);
      await page.mouse.up();
      await card(page, 7).focus();
      await page.keyboard.press("Space");
      await page.keyboard.press("ArrowDown");
      assert.equal(await focused(page), "16");
      assert.deepEqual(await onScreen(page), start);
      await checkAxe(page);
    });

  inPage("holds a thousand cards", {}, async (page) => {
    await visit(page, "/ada/crowd/board");
    const list = column(page, "To do").locator(".column-cards");
    const count = () => list.locator("[data-card]").count();
    assert.ok((await count()) < 100);
    await until(
      async () => {
        await list.evaluate((one) => one.scrollTo(0, one.scrollHeight));
        return count();
      },
      600,
      20_000,
    );
    const numbers = (await onScreen(page))["To do"];
    assert.deepEqual(
      numbers,
      Array.from({ length: 600 }, (_, n) => n + 1),
    );

    // Others' news do not move what one looks at.
    await list.evaluate((one) => one.scrollTo(0, 20_000));
    const top = () => list.evaluate((one) => one.scrollTop);
    const now = await top();
    const moved = await fetch(
      `${address}/api/blood-source/v1/repos/ada/crowd/board/cards/600`,
      {
        method: "DELETE",
        headers: { Authorization: `token ${people.bo.token}` },
      },
    );
    assert.ok(moved.ok);
    await until(async () => {
      await page.evaluate(() => window.dispatchEvent(new Event("focus")));
      return count();
    }, 599);
    assert.equal(await top(), now);

    // To the end of a long column that was never scrolled to.
    await button(page, "Move #1200 to…").click();
    await page
      .getByRole("combobox", { name: "Column" })
      .selectOption({ label: "Doing" });
    await page
      .getByRole("combobox", { name: "Place" })
      .selectOption({ label: "At the end" });
    await button(page, "Move").click();
    await until(async () => (await onScreen(page)).Doing.at(-1), 1200);
    assert.equal((await onScreen(page)).Doing.length, 251);

    // Carrying a card over many others stays quick. What counts is the time that the page computes, not how long
    // it waits for a processor: other tests run beside this one.
    await list.evaluate((one) => one.scrollTo(0, 0));
    await drag(page, card(page, 1), await middle(card(page, 3)));
    await page.locator(".by-pointer").waitFor({ state: "attached" });
    const chrome = await page.context().newCDPSession(page);
    await chrome.send("Performance.enable", { timeDomain: "threadTicks" });
    const computed = async () => {
      const { metrics } = await chrome.send("Performance.getMetrics");
      return metrics.find((one) => one.name === "TaskDuration").value * 1000;
    };
    const STEPS = 30;
    const before = await computed();
    await page.evaluate(async (steps) => {
      const box = document.querySelector(".by-pointer").getBoundingClientRect();
      for (let n = 0; n < steps; n++) {
        window.dispatchEvent(
          new PointerEvent("pointermove", {
            bubbles: true,
            isPrimary: true,
            pointerId: 1,
            clientX: box.left + 50,
            clientY: box.top + (n % 2 ? -150 : 150),
          }),
        );
        await new Promise((done) =>
          requestAnimationFrame(() => setTimeout(done)),
        );
      }
    }, STEPS);
    const step = ((await computed()) - before) / STEPS;
    console.log(
      `    a step of dragging among 850 loaded cards: ${step.toFixed(1)} ms`,
    );
    assert.ok(step > 0 && step < 150, `${step} ms`);
    await page.keyboard.press("Escape");
    await page.mouse.up();
  });

  inPage("shows strange words as they are", {}, async (page) => {
    await visit(page, "/ada/strange/board");
    assert.equal(await page.locator(".board img, .board script").count(), 0);
    await card(page, 1).getByText("2 more").waitFor();
    await checkAxe(page);
  });

  inPage("says that there is nothing yet", {}, async (page) => {
    await visit(page, "/ada/bare/board");
    await page
      .getByText("This repository has no issues or merge requests yet.")
      .waitFor();
    await checkAxe(page);
  });

  for (const size of [NARROW, NARROWEST, DESKTOP])
    for (const name of ["engine-room", "strange", "bare"])
      inPage(
        `fits ${name} into ${size.width} pixels`,
        { size, touch: size !== DESKTOP },
        async (page) => {
          await visit(page, `/ada/${name}/board`);
          const [wide, high] = await page.evaluate(() => [
            document.documentElement.scrollWidth - innerWidth,
            Math.max(
              ...[...document.querySelectorAll(".column")].map(
                (c) => c.scrollWidth - c.clientWidth,
              ),
            ),
          ]);
          assert.ok(wide <= 0, `the page is ${wide} pixels too wide`);
          assert.ok(high <= 0, `a column is ${high} pixels too wide`);
          await checkAxe(page);
          if (size === DESKTOP) return;
          // What one opens comes into view.
          const off = page.getByRole("button", { name: /^Not on the board/ });
          await off.click();
          await until(async () => {
            const box = await column(page, "Not on the board").boundingBox();
            return Boolean(box && box.x >= 0 && box.x < 40);
          }, true);
          await off.click();

          await button(page, "Add a column").click();
          await page.getByRole("dialog").waitFor();
          await checkAxe(page);
        },
      );
});
