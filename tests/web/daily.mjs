import assert from "node:assert/strict";
import { test } from "node:test";
import { launch, openTab } from "./browser.mjs";

test("sign in, read private code and an issue, merge, save settings, publish, write a wiki page, switch the wiki off and on, hear of a mention and mirror", async () => {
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

    await page.getByRole("link", { name: "Appearance" }).click();
    const radio = (name) => page.getByRole("radio", { name, exact: true });
    const background = () => page.locator("body").evaluate((body) => getComputedStyle(body).backgroundColor);
    await radio("System").waitFor();
    assert.ok(await radio("System").isChecked());
    assert.ok(await radio("Standard").isChecked());
    await page.emulateMedia({ colorScheme: "light" });
    const light = await background();
    await page.emulateMedia({ colorScheme: "dark" });
    assert.notEqual(await background(), light);
    await radio("Light").check();
    const standard = await page.locator("main").boundingBox();
    await radio("Wide").check();
    await page.reload();
    await radio("Wide").waitFor();
    assert.equal(await background(), light);
    assert.ok((await page.locator("main").boundingBox()).width > standard.width);

    await page.goto("/ada/engine/src/branch/main/file");
    await text("commit 0");
    await button("More about this file").click();
    await button("Code font").click();
    await page.getByRole("radio", { name: "Commit Mono" }).check();
    await page.reload();
    await text("commit 0");
    const font = await page.locator(".lines pre").first().evaluate((el) => getComputedStyle(el).fontFamily);
    assert.match(font, /^"?Commit Mono/);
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

    await page.goto("/ada/engine/settings/actions");
    const storage = page.getByRole("region", { name: "Artifact storage" });
    const saveStorage = () => storage.getByRole("button", { name: "Save" }).click();
    await storage.getByRole("radio", { name: /Use your own S3-compatible bucket/ }).check();
    await field("S3 endpoint").fill("https://s3.us-west-004.backblazeb2.com");
    await field("Region").fill("us-west-004");
    await field("Bucket name").fill("private-builds");
    await field("Access key ID").fill("example-id");
    await field("Secret access key").fill("example-secret");
    await saveStorage();
    await text("Artifact storage settings saved.");
    assert.equal(await field("Secret access key").inputValue(), "");
    await page.reload();
    await field("Bucket name").waitFor();
    assert.equal(await field("Bucket name").inputValue(), "private-builds");
    assert.equal(await field("Region").inputValue(), "us-west-004");
    assert.equal(await field("Access key ID").inputValue(), "");
    assert.equal(await field("Secret access key").inputValue(), "");
    await storage.getByRole("radio", { name: "Keep artifacts on this server" }).check();
    await saveStorage();
    await text("Artifact storage settings saved.");
    await page.reload();
    assert.ok(await storage.getByRole("radio", { name: "Keep artifacts on this server" }).isChecked());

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

    await page.goto("/ada/engine");
    await button("Star ada/engine").click();
    await page.getByRole("button", { name: /^Starred/ }).waitFor();
    await page.getByRole("button", { name: /^Watch:/ }).click();
    await page.getByText("Every issue, merge request, comment and release.").click();
    await page.getByRole("button", { name: /^Watching:/ }).waitFor();
    const count = page.locator(".bell-count");
    await fetch(`${process.env.SITE}/api/v1/repos/ada/engine/issues/${process.env.ISSUE}/comments`, {
      method: "POST",
      headers: { Authorization: `token ${process.env.BOB}`, "Content-Type": "application/json" },
      body: JSON.stringify({ body: "@ada please look" }),
    }).then((answer) => assert.equal(answer.status, 201));
    // The server delivers it in the background.
    for (;;) {
      const answer = await page.request.get("/api/v1/notifications/new");
      if ((await answer.json()).new > 0) break;
      await page.waitForTimeout(100);
    }
    await page.reload();
    await count.getByText("1 unread").waitFor();
    await page.getByRole("banner").getByRole("link", { name: /^Notifications/ }).click();
    await page.getByRole("main").getByRole("link", { name: /Replace the valve/ }).click();
    await text("@ada please look");
    await count.waitFor({ state: "detached" });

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
