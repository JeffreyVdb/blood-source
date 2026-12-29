import assert from "node:assert/strict";
import { test } from "node:test";
import { launch, openTab } from "./browser.mjs";

test("sign in, read private code and an issue, merge, save settings, publish, write a wiki page, switch the wiki off and on and mirror", async () => {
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
    await page.getByRole("region", { name: "About this repository" }).getByRole("button", { name: "Save" }).click();
    await text("The settings are saved.");
    await page.goto("/ada/engine/releases/new");
    await page.locator("#tag").fill("v1");
    await field("Notes").fill("Valve kit");
    await button("Publish").click();
    await text("Valve kit");

    await page.goto("/ada/engine/wiki");
    await page.getByRole("link", { name: "Write the first page" }).click();
    await page.getByRole("textbox", { name: "Text" }).fill("Check the pump");
    await button("Save the page").click();
    await text("Check the pump");

    await page.goto("/ada/engine/settings/issues");
    const tab = page.getByRole("navigation", { name: "ada/engine" }).getByRole("link", { name: "Wiki" });
    const turnWiki = async (on) => {
      await page.getByRole("checkbox", { name: "Wiki", exact: true }).setChecked(on);
      await page.getByRole("region", { name: "On or off" }).getByRole("button", { name: "Save" }).click();
      await tab.waitFor({ state: on ? "visible" : "detached" });
    };
    await tab.waitFor();
    await turnWiki(false);
    await turnWiki(true);
    await tab.click();
    await text("Check the pump");

    await page.goto("/ada/engine/settings/mirrors");
    await page.getByRole("link", { name: "Add a mirror" }).click();
    await field("Address of the other repository").fill(`${process.env.SITE}/ada/copy.git`);
    await field("Password or token").fill(process.env.TOKEN);
    await button("Add this mirror").click();
    await text("Synced");
    assert.deepEqual(page.problems, []);
  } finally {
    await browser.close();
  }
});
