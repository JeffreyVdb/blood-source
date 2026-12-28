import assert from "node:assert/strict";
import { test } from "node:test";
import { launch, openTab } from "./browser.mjs";

test("sign in, read private code and an issue, merge and save settings", async () => {
  const browser = await launch();
  try {
    const page = await openTab(browser, { address: process.env.SITE });
    const button = (name) => page.getByRole("button", { name, exact: true });
    const field = (name) => page.getByLabel(name, { exact: true });
    const text = (name) => page.getByText(name, { exact: true }).first().waitFor();
    await page.goto("/user/settings/tokens");
    await page.getByRole("main").getByRole("link", { name: "Sign in" }).click();
    await field("Account name").fill("ada");
    await field("Password").fill(process.env.PASSWORD);
    await field("Password").press("Enter");
    await text("Your tokens");

    await page.goto("/ada/engine/src/branch/main/file");
    await text("commit 0");
    await page.goto(`/ada/engine/issues/${process.env.ISSUE}`);
    await text("Replace the valve");
    await page.goto(`/ada/engine/pulls/${process.env.MR}`);
    await button("Merge…").click();
    await field("Title of the commit").fill("Bring both lines");
    await button("Merge now").click();
    await text("Merged");

    await page.goto("/ada/engine/settings");
    await field("Description").fill("Pump and valve");
    await button("Save").click();
    await text("The settings are saved.");
    assert.deepEqual(page.problems, []);
  } finally {
    await browser.close();
  }
});
