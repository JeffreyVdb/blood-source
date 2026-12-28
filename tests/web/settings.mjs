// Settings, administration, signing in and invitations in a real browser. example_settings.py has
// who is in it. Tests that change the same thing are one test, because all run side by side.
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
const PASSWORD = "six drops of blood";
const LONG =
  "a-repository-with-a-name-that-goes-on-and-on-until-there-is-no-room-for-any-more-of-it-in-a-name-xyz";
const axe = axeSource;

let browser;
before(async () => (browser = await launch()));
after(() => browser.close());

function inPage(name, options, run) {
  it(name, { timeout: 60_000 }, async () => {
    const { who, ...rest } = options;
    const page = await openTab(browser, {
      address,
      cookie: people[who]?.cookie,
      ...rest,
    });
    // Whatever a name says, nothing of it may run.
    page.on("dialog", (dialog) => {
      if (dialog.type() !== "beforeunload")
        page.problems.push(`dialog: ${dialog.message()}`);
    });
    try {
      await run(page);
      assert.deepEqual(page.problems, []);
    } finally {
      await page.context().close();
    }
  });
}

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

const button = (page, name) => page.getByRole("button", { name, exact: true });
// Not the parts of a page, which can have the name of their only field.
const field = (page, name) =>
  page
    .getByLabel(name, { exact: true })
    .and(page.locator("input, select, textarea"));
const part = (page, name) => page.getByRole("region", { name, exact: true });
const says = (page, words) => page.getByText(words).first().waitFor();
const focusedField = (page) =>
  page.evaluate(() => document.activeElement?.getAttribute("name"));

const EVERYWHERE = [
  ["dot", "/dot/valves/settings"],
  ["dora", "/dot/valves/settings"],
  ["dora", "/dot/valves/settings/danger"],
  ["dot", "/dot/given/settings/danger"],
  ["dora", "/user/waiting"],
  ["dora", "/dot/valves/settings/tags"],
  ["dot", "/dot/valves/settings/keys"],
  ["dot", `/dot/${LONG}/settings`],
  ["dot", `/dot/${LONG}/settings/people`],
  ["dot", `/dot/${LONG}/settings/danger`],
  ["dot", "/dot/trunks/settings"],
  ["noura", "/user/settings"],
  ["dot", "/user/settings/emails"],
  ["dot", "/user/settings/sign-in"],
  ["dot", "/user/settings/sign-in?error=identity-taken"],
  ["dot", "/user/settings/keys"],
  ["dot", "/user/settings/tokens"],
  ["dot", "/user/settings/agents"],
  ["dot", "/user/settings/agents/dot-helper"],
  ["dot", "/user/settings/deleted"],
  ["evil", "/user/settings/deleted"],
  ["ada", "/admin"],
  ["ada", "/admin?q=nobody-has-this-name"],
  ["ada", "/admin/people/evil"],
  ["ada", "/admin/people/dot"],
  ["ada", "/admin/people/dot-helper"],
  ["ada", "/admin/invitations"],
  ["ada", "/admin/repositories"],
  ["ada", "/admin/repositories?state=deleted"],
  ["ada", "/admin/server"],
  [undefined, "/user/login?error=identity-taken"],
  [undefined, "/invite#wrong"],
];

describe("pages of settings", { concurrency: 6 }, () => {
  let pool;
  before(() => (pool = contextPool(browser, { address })));
  after(() => pool.close());
  for (const [who, path] of EVERYWHERE) {
    for (const [name, size] of [
      ["desktop", DESKTOP],
      ["phone", PHONE],
      ["a narrow phone", NARROW],
    ]) {
      it(
        `${path} for ${who ?? "nobody"} on ${name}`,
        { timeout: 60_000 },
        async () => {
          const page = await pool.open({
            cookie: people[who]?.cookie,
            size,
            touch: size !== DESKTOP,
          });
          page.on("dialog", (dialog) => {
            if (dialog.type() !== "beforeunload")
              page.problems.push(`dialog: ${dialog.message()}`);
          });
          try {
            await visit(page, path);
            const title = await page.locator("main h1").textContent();
            assert.ok(!/Nothing here|did not load|can't be shown/.test(title));
            const [inner, wide] = await page.evaluate(() => [
              innerWidth,
              document.documentElement.scrollWidth,
            ]);
            assert.ok(wide <= inner, `${wide} wide in a window of ${inner}`);
            await checkAxe(page);
            assert.deepEqual(page.problems, []);
          } finally {
            await page.close();
          }
        },
      );
    }
  }
});

describe("who sees settings", { concurrency: 4 }, () => {
  inPage(
    "nobody else sees that /admin exists",
    { who: "dot" },
    async (page) => {
      for (const path of ["/admin", "/admin/people/ada", "/admin/server"]) {
        const response = await visit(page, path);
        assert.equal(response.status(), 404);
        assert.equal(
          await page.locator("main h1").textContent(),
          "Nothing here",
        );
        assert.equal(await page.getByText("Invitations").count(), 0);
      }
    },
  );

  inPage("strangers are asked to sign in", {}, async (page) => {
    await visit(page, "/user/settings/tokens");
    assert.equal(
      await page.locator("main h1").textContent(),
      "Sign in to see this page",
    );
  });

  inPage(
    "who administers without owning is told why something is missing",
    { who: "dora" },
    async (page) => {
      await visit(page, "/dot/valves/settings/danger");
      await says(page, "Only an owner of the repository can delete it.");
      await says(page, "Only an owner of the repository can make it public.");
      assert.equal(await button(page, "Delete this repository").count(), 0);
      await page.getByRole("link", { name: "General", exact: true }).click();
      await says(page, "Only an owner of the repository can rename it.");
    },
  );

  inPage(
    "who may only read has no settings",
    { who: "noura" },
    async (page) => {
      await visit(page, `/dot/${LONG}`);
      assert.equal(
        await page.getByRole("link", { name: "Settings", exact: true }).count(),
        0,
      );
      await visit(page, `/dot/${LONG}/settings`);
      assert.equal(
        await page.locator("main h1").textContent(),
        "You do not have permission to see this page",
      );
    },
  );
});

describe("settings of a repository", { concurrency: 4 }, () => {
  inPage(
    "are saved, keep what was typed, and rename",
    { who: "dot" },
    async (page) => {
      await visit(page, "/dot/spare/settings");
      await field(page, "Description").fill("Parts in the <b>blue</b> box");
      await field(page, "Website").fill("not an address");
      await button(part(page, "About this repository"), "Save").click();
      await says(page, "The website has to begin with http");
      assert.equal(await focusedField(page), "website");
      assert.equal(
        await field(page, "Description").inputValue(),
        "Parts in the <b>blue</b> box",
      );
      await field(page, "Website").fill("https://example.org/spare");
      await button(part(page, "About this repository"), "Save").click();
      await says(page, "The settings are saved.");

      await field(page, "Name of the repository").fill("valves");
      await button(page, "Rename").click();
      await part(page, "Name").locator(".error").waitFor();
      assert.equal(await focusedField(page), "repo-name");
      await field(page, "Name of the repository").fill("spare-parts");
      await button(page, "Rename").click();
      await page.waitForURL("**/dot/spare-parts/settings");
      await says(page, "The repository has its new name.");
      assert.equal(
        await field(page, "Website").inputValue(),
        "https://example.org/spare",
      );
      // The old address leads to the new one.
      await visit(page, "/dot/spare/settings");
      await page.waitForURL("**/dot/spare-parts/settings");
    },
  );

  inPage("protects tags by a pattern", { who: "dot" }, async (page) => {
    await visit(page, "/dot/shared/settings/tags");
    await says(page, "No tag is protected.");
    await button(page, "Protect tags").click();
    assert.equal(await focusedField(page), "tag-pattern");
    await button(page, "Protect tags").click();
    await says(page, "Enter the name of a tag or a pattern.");
    await field(page, "Tag or pattern").fill("/(/");
    await button(page, "Protect tags").click();
    await says(page, "This is not a valid name or pattern for tags");
    await field(page, "Tag or pattern").fill("v*");
    await page.getByRole("button", { name: /^Choose/ }).click();
    await page.getByRole("checkbox", { name: /Dot Vessel/ }).click();
    await page.keyboard.press("Escape");
    await button(page, "Protect tags").click();
    await says(page, "Only dot may create, move or delete them.");
    await button(page, "Change the rule for v*").click();
    await field(page, "Tag or pattern").fill("/^v[0-9]+$/");
    await button(page, "Save").click();
    await button(page, "Delete the rule for /^v[0-9]+$/").click();
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Delete the rule" })
      .click();
    await says(page, "No tag is protected.");
  });

  inPage(
    "adds a deploy key, switches it off and deletes it",
    { who: "dot" },
    async (page) => {
      await visit(page, "/dot/shared/settings/keys");
      await says(page, "There are no deploy keys.");
      await button(page, "Add the key").click();
      await says(page, "Paste a public key.");
      await field(page, "Public key").fill(
        "-----BEGIN OPENSSH PRIVATE KEY-----",
      );
      await button(page, "Add the key").click();
      await says(page, "This is the private key");
      await field(page, "Public key").fill(
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl pump@example",
      );
      await page.getByRole("checkbox", { name: /^It may write/ }).check();
      await button(page, "Add the key").click();
      await says(page, "The key is added.");
      await says(page, "Read and write");
      await button(page, "Switch off the key pump@example").click();
      await button(page, "Switch on the key pump@example").click();
      await button(page, "Switch off the key pump@example").waitFor();
      await button(page, "Delete the key pump@example").click();
      await page
        .getByRole("dialog")
        .getByRole("button", { name: "Delete the key" })
        .click();
      await says(page, "There are no deploy keys.");
    },
  );

  inPage("the default branch", { who: "dot" }, async (page) => {
    await visit(page, "/dot/trunks/settings");
    const branch = field(page, "Default branch");
    assert.equal(await branch.inputValue(), "main");
    await branch.selectOption("next/نص-🩸");
    await button(part(page, "About this repository"), "Save").click();
    await says(page, "The settings are saved.");
    await page.reload();
    assert.equal(await branch.inputValue(), "next/نص-🩸");
  });

  inPage(
    "adds a collaborator by name, changes the role and removes them",
    { who: "dot" },
    async (page) => {
      await visit(page, "/dot/shared/settings/people");
      await says(page, "Nobody was added to this repository.");
      const name = field(page, "Name of the account");
      await button(page, "Add").click();
      await says(page, "Enter the name of an account.");
      await name.fill("nobody-of-this-name");
      await button(page, "Add").click();
      await says(page, "There is no account with this name.");
      await name.fill("dot");
      await button(page, "Add").click();
      await says(page, "This is the owner");
      await name.fill("dor");
      await page.getByRole("option", { name: "dora" }).waitFor();
      await name.press("ArrowDown");
      await name.press("Enter");
      assert.equal(await name.inputValue(), "dora");
      await field(page, "Role").selectOption("read");
      await button(page, "Add").click();
      await says(page, "The collaborator is added.");
      assert.equal(await name.inputValue(), "");
      await field(page, "Role of dora").selectOption("admin");
      await says(page, "dora can now administer this repository.");
      await button(page, "Remove dora").click();
      await says(page, "Nobody was added to this repository.");
      // The row is gone, and with it the button. The focus is still near.
      await page.waitForFunction(
        () => document.activeElement?.textContent === "Collaborators",
      );
    },
  );

  inPage(
    "archives, makes public with its name typed, transfers",
    { who: "dot" },
    async (page) => {
      await visit(page, "/dot/moving/settings/danger");
      await button(page, "Archive it").click();
      await says(page, "The repository is archived.");
      await says(page, "Unarchive it first to change who can see it.");
      await page.getByRole("link", { name: "General", exact: true }).click();
      await says(page, "This repository is archived");
      assert.equal(await button(page, "Save").count(), 0);
      await page
        .getByRole("link", { name: "Danger zone", exact: true })
        .click();
      await button(page, "Unarchive it").click();
      await button(page, "Archive it").waitFor();

      await button(page, "Make it public").click();
      const dialog = page.getByRole("dialog");
      const act = dialog.getByRole("button", { name: "Make it public" });
      assert.ok(await act.isDisabled());
      await checkAxe(page);
      await page.keyboard.press("Escape");
      await dialog.waitFor({ state: "detached" });
      await button(page, "Make it public").click();
      await page.keyboard.type("dot/moving");
      await page.keyboard.press("Enter");
      await says(page, "The repository is public now.");
      await button(page, "Make it private").click();
      await dialog.getByRole("button", { name: "Make it private" }).click();
      await says(page, "The repository is private now.");

      await button(page, "Transfer it").click();
      await says(page, "Enter who gets the repository.");
      await field(page, "New owner").fill("dot");
      await button(page, "Transfer it").click();
      await says(page, "This is the owner, who can do everything already.");
      await field(page, "New owner").fill("dot-works");
      await button(page, "Transfer it").click();
      await dialog.waitFor();
      await page.keyboard.type("dot/moving");
      await dialog.getByRole("button", { name: "Transfer it" }).click();
      await page.waitForURL("**/dot-works/moving");
      await says(page, "The repository belongs to dot-works now.");
    },
  );

  inPage(
    "offers a repository, takes that back, and somebody accepts it",
    { who: "dot" },
    async (page) => {
      await visit(page, "/dot/leaving/settings/danger");
      const dialog = page.getByRole("dialog");
      const offer = async () => {
        await field(page, "New owner").fill("dora");
        await button(page, "Transfer it").click();
        await dialog
          .getByText("Nothing changes until dora accepts it.")
          .waitFor();
        await page.keyboard.type("dot/leaving");
        await dialog.getByRole("button", { name: "Offer it" }).click();
        await says(page, "dot offers this repository to dora.");
      };
      await offer();
      await checkAxe(page);

      const dora = await openTab(browser, {
        address,
        cookie: people.dora.cookie,
      });
      await visit(dora, "/dot/leaving");
      await dora.getByRole("heading", { name: "Nothing here" }).waitFor();
      await visit(dora, "/user/waiting");
      const row = (from) => from.locator("li", { hasText: "dot/leaving" });
      await row(dora).getByText("dot offers it to dora.").waitFor();
      await checkAxe(dora);

      await button(page, "Take the offer back").click();
      await says(page, "The offer is taken back.");
      await row(dora)
        .getByRole("button", { name: "Accept dot/leaving" })
        .click();
      await says(
        dora,
        "This offer is no longer available. Reload the page to see current offers.",
      );

      await offer();
      await visit(dora, "/user/waiting");
      await row(dora)
        .getByRole("button", { name: "Refuse dot/leaving" })
        .click();
      await says(dora, "You refused dot/leaving. It stays with its owner.");
      await row(dora).waitFor({ state: "detached" });

      await visit(page, "/dot/leaving/settings/danger");
      await offer();
      await visit(dora, "/user/waiting");
      await row(dora)
        .getByRole("button", { name: "Accept dot/leaving" })
        .click();
      await dora.waitForURL("**/dora/leaving");
      await says(dora, "The repository belongs to dora now.");
      assert.deepEqual(dora.problems, []);
      await dora.context().close();
    },
  );

  inPage("deletes, and takes it back", { who: "dot" }, async (page) => {
    await visit(page, "/dot/fading/settings/danger");
    await button(page, "Delete this repository").click();
    await page.keyboard.type("dot/fading");
    await page
      .getByRole("dialog")
      .getByRole("button", { name: "Delete this repository" })
      .click();
    await page.waitForURL("**/dot");
    await visit(page, "/user/settings/deleted");
    const row = page.locator("li", { hasText: "dot/fading" });
    await row.getByRole("button", { name: "Restore" }).click();
    await page.getByRole("link", { name: "dot/fading" }).waitFor();
    await visit(page, "/dot/fading");
    assert.notEqual(
      await page.locator("main h1").textContent(),
      "Nothing here",
    );
  });
});

describe("settings of an account", { concurrency: 4 }, () => {
  inPage(
    "asks before leaving only when something was typed",
    { who: "dora" },
    async (page) => {
      await visit(page, "/user/settings");
      const keys = page.getByRole("link", { name: "SSH keys", exact: true });
      const profile = page.getByRole("link", { name: "Profile", exact: true });
      const name = field(page, "Full name");
      await name.focus();
      await keys.click();
      await field(page, "Public key").waitFor();
      await profile.click();
      // Typed and taken back is not a change.
      await name.fill("Somebody");
      await name.fill("Dora Blume");
      await keys.click();
      await field(page, "Public key").waitFor();
      await profile.click();

      await name.fill("Dora <i>B.</i>");
      await keys.click();
      await says(page, "Leave without saving?");
      await checkAxe(page);
      await button(page, "Stay here").click();
      assert.equal(await name.inputValue(), "Dora <i>B.</i>");
      await button(page, "Save").click();
      await says(page, "Your profile is saved.");
      await keys.click();
      await field(page, "Public key").fill("half a key");
      await profile.click();
      await button(page, "Leave without saving").click();
      await name.waitFor();
      assert.equal(await name.inputValue(), "Dora <i>B.</i>");

      // The browser asks as well when the whole page goes.
      await name.fill("Dora B.");
      const asked = page.waitForEvent("dialog");
      const reload = page.reload();
      const dialog = await asked;
      assert.equal(dialog.type(), "beforeunload");
      await dialog.accept();
      await reload;
    },
  );

  inPage(
    "keeps what was typed when the server is gone",
    { who: "dora" },
    async (page) => {
      await visit(page, "/user/settings/emails");
      await page.route("**/api/v1/user/emails", (route) => route.abort());
      await field(page, "Email address").fill("dora@example.org");
      await button(page, "Add").click();
      await says(page, "The server is not responding.");
      assert.equal(
        await field(page, "Email address").inputValue(),
        "dora@example.org",
      );
      page.problems.length = 0;
    },
  );

  inPage("email addresses", { who: "evil" }, async (page) => {
    await visit(page, "/user/settings/emails");
    await field(page, "Email address").fill("no address");
    await button(page, "Add").click();
    await says(page, "This is not an email address");
    await field(page, "Email address").fill("first@evil.example");
    await button(page, "Add").click();
    await says(page, "The address is added.");
    await field(page, "Email address").fill("first@evil.example");
    await button(page, "Add").click();
    await says(page, "This email address is already in use.");
    await field(page, "Email address").fill("second@evil.example");
    await button(page, "Add").click();
    await button(page, "Remove second@evil.example").click();
    await button(page, "Remove the address").click();
    await says(page, "The address is removed.");
    assert.equal(await page.getByText("Not confirmed").count(), 1);
  });

  inPage("a key, but never the private one", { who: "evil" }, async (page) => {
    await visit(page, "/user/settings/keys");
    const key = field(page, "Public key");
    const sent = [];
    page.on("request", (r) => r.method() === "POST" && sent.push(r.url()));
    await key.fill(
      "-----BEGIN OPENSSH PRIVATE KEY-----\nabc\n-----END OPENSSH PRIVATE KEY-----",
    );
    await button(page, "Add the key").click();
    await says(page, "This is the private key");
    assert.deepEqual(sent, []);
    await key.fill("ssh-ed25519 AAAA");
    await button(page, "Add the key").click();
    await page.locator(".note .error").waitFor();
    await key.fill(
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAABAgMEBQYHCAkKCwwNDg8QERITFBUWFxgZGhscHR4f <script>alert(3)</script>",
    );
    await button(page, "Add the key").click();
    await says(page, "The key is added.");
    await page.getByText("SHA256:").waitFor();
    await button(page, "Delete the key <script>alert(3)</script>").click();
    await button(page, "Delete the key").click();
    await says(page, "You have no keys yet.");
  });

  inPage(
    "a token is shown once, and does what was chosen",
    { who: "dot" },
    async (page) => {
      await visit(page, "/user/settings/tokens");
      await button(page, "Create the token").click();
      await says(page, "Enter a name that says what the token is for.");
      await field(page, "Name").fill("backup");
      await button(page, "Create the token").click();
      await says(page, "There is a token with this name already.");
      await field(page, "Name").fill("builds");
      await page.getByRole("radio", { name: "Something else" }).check();
      await button(page, "Create the token").click();
      await says(page, "Choose at least one thing that the token may do.");
      await page.locator("#scope-repository").selectOption("read");
      await page.getByRole("radio", { name: "Only some repositories" }).check();
      await button(page, "Create the token").click();
      await says(page, "Add at least one repository.");
      const repository = field(page, "Repository");
      await repository.fill("ada/notes");
      await repository.press("Enter");
      await says(
        page,
        "There is no repository with this name that you can see.",
      );
      await repository.fill("dot/valves");
      await repository.press("Enter");
      await button(page, "Remove dot/valves").waitFor();
      await checkAxe(page);
      await button(page, "Create the token").click();
      const token = await page.locator(".shown-once code").textContent();
      const ask = (path) =>
        fetch(address + path, {
          headers: { Authorization: `token ${token}` },
        }).then((r) => r.status);
      assert.equal(await ask("/api/v1/repos/dot/valves"), 200);
      assert.equal(await ask("/api/v1/repos/dot/fading"), 404);
      assert.equal(await ask("/api/v1/user/emails"), 403);
      await page.reload();
      await says(page, "Only in dot/valves");
      assert.equal(await page.locator(".shown-once").count(), 0);
      await button(page, "Delete the token builds").click();
      await button(page, "Delete the token").click();
      await says(page, "The token is deleted.");
      assert.equal(await ask("/api/v1/repos/dot/valves"), 401);
    },
  );

  inPage(
    "a password, sessions, and what they do to each other",
    {},
    async (page) => {
      const signIn = async (tab, password) => {
        await visit(
          tab,
          "/user/login?redirect_to=%2Fuser%2Fsettings%2Fsign-in",
        );
        await field(tab, "Account name").fill("noura");
        await field(tab, "Password").fill(password);
        await button(tab, "Sign in").click();
        await tab.waitForURL("**/user/settings/sign-in");
        await tab.locator("main h1").waitFor();
      };
      const other = await openTab(browser, { address });
      try {
        await signIn(other, PASSWORD);
        await signIn(page, PASSWORD);
        await field(page, "Password you have now").fill("wrong one, sorry");
        await field(page, "New password").fill("seven drops of blood");
        await button(page, "Change the password").click();
        await says(page, "This is not your password.");
        assert.equal(await focusedField(page), "current-password");
        assert.equal(
          await field(page, "New password").inputValue(),
          "seven drops of blood",
        );
        await field(page, "New password").fill("short");
        await button(page, "Change the password").click();
        await says(page, "Use at least 12 characters.");
        await field(page, "Password you have now").fill(PASSWORD);
        await field(page, "New password").fill("seven drops of blood");
        await button(page, "Change the password").click();
        await says(page, "The new password is set");
        await other.reload();
        await says(other, "Sign in to see this page");

        await signIn(other, "seven drops of blood");
        await page.reload();
        assert.equal(await page.getByText("This browser").count(), 1);
        await button(page, "End all other sessions").click();
        await says(page, "All other sessions have ended.");
        await other.reload();
        await says(other, "Sign in to see this page");
      } finally {
        await other.context().close();
      }
    },
  );

  inPage("an agent from beginning to end", { who: "dora" }, async (page) => {
    await visit(page, "/user/settings/agents");
    await field(page, "Account name").fill("dot");
    await button(page, "Create the agent").click();
    await says(page, "This name is taken.");
    await field(page, "Account name").fill("dora-helper");
    await button(page, "Create the agent").click();
    await page.waitForURL("**/user/settings/agents/dora-helper");
    await part(page, "Its tokens")
      .getByLabel("Name", { exact: true })
      .fill("t");
    await button(page, "Create the token").click();
    await page.locator(".shown-once code").waitFor();
    await button(page, "Delete this agent").click();
    await page.keyboard.type("dora-helper");
    await page.keyboard.press("Enter");
    await page.waitForURL("**/user/settings/agents");
    await says(page, "You have no agents yet.");
  });
});

describe("administration", { concurrency: 4 }, () => {
  inPage("finds people while one types", { who: "ada" }, async (page) => {
    await visit(page, "/admin");
    const search = page.getByRole("searchbox");
    await search.pressSequentially("dot-h");
    await page.waitForURL("**/admin?q=dot-h");
    await says(page, "1 account with “dot-h” in the name");
    assert.equal(await search.inputValue(), "dot-h");
    await page.getByRole("link", { name: "dot-helper" }).click();
    await says(page, "Agent of");
  });

  inPage(
    "invites somebody, who gets in, is confirmed, disabled and deleted",
    { who: "ada" },
    async (page) => {
      await visit(page, "/admin/invitations");
      await field(page, "Only for this email address").fill("nonsense");
      await button(page, "Create an invitation").click();
      await page.locator(".note .error").first().waitFor();
      await field(page, "Only for this email address").fill("");
      await button(page, "Create an invitation").click();
      const link = await page.locator(".shown-once code").textContent();
      assert.ok(link.startsWith(`${address}/invite#`), link);

      const guest = await openTab(browser, { address });
      try {
        await visit(guest, link.replace(address, ""));
        await checkAxe(guest);
        await field(guest, "Account name").fill("dot");
        await field(guest, "Password").fill("a door that opens once");
        await button(guest, "Create account").click();
        await says(guest, "This name is taken.");
        await field(guest, "Account name").fill("guest");
        await button(guest, "Create account").click();
        await button(guest, "Account: guest").waitFor();
        await visit(guest, "/user/settings/emails");
        await field(guest, "Email address").fill("guest@example.org");
        await button(guest, "Add").click();
        await says(guest, "Not confirmed");

        await visit(page, "/admin/people/guest");
        await button(page, "Confirm guest@example.org").click();
        await says(page, "guest@example.org is confirmed.");
        await field(page, "Account name").fill("ada");
        await button(page, "Rename").click();
        await says(page, "This name is taken.");
        await field(page, "Account name").fill("visitor");
        await button(page, "Rename").click();
        await page.waitForURL("**/admin/people/visitor");

        await button(page, "Make an administrator").click();
        await page
          .getByRole("dialog")
          .getByRole("button", { name: "Make an administrator" })
          .click();
        await says(page, "visitor is an administrator now.");
        await button(page, "Take administration away").click();
        await button(page, "Take it away").click();
        await button(page, "Make an administrator").waitFor();

        await button(page, "Disable the account").click();
        await page
          .getByRole("dialog")
          .getByRole("button", { name: "Disable the account" })
          .click();
        await button(page, "Enable the account").waitFor();
        await guest.reload();
        await says(guest, "Sign in to see this page");
      } finally {
        await guest.context().close();
      }
      await button(page, "Enable the account").click();
      await button(page, "Delete the account").click();
      await page.keyboard.type("visitor");
      await page.keyboard.press("Enter");
      await page.waitForURL("**/admin");
      assert.equal(
        await page.getByRole("link", { name: "visitor" }).count(),
        0,
      );
    },
  );

  inPage(
    "creates an account, and revokes an invitation",
    { who: "ada" },
    async (page) => {
      await visit(page, "/admin");
      await page.getByText("Create an account yourself").click();
      await button(page, "Create the account").click();
      await says(page, "Enter a name for the account.");
      await field(page, "Account name").fill("made-by-ada");
      await field(page, "Email address").fill("nonsense");
      await button(page, "Create the account").click();
      await says(page, "This is not an email address");
      await field(page, "Email address").fill("");
      await button(page, "Create the account").click();
      await page.waitForURL("**/admin/people/made-by-ada");
      await visit(page, "/admin/invitations");
      await button(
        page,
        "Revoke the invitation for new.colleague@example.org",
      ).click();
      await button(page, "Revoke it").click();
      await says(page, "Revoked");
    },
  );

  inPage(
    "an administrator can't shut themselves out",
    { who: "ada" },
    async (page) => {
      await visit(page, "/admin/people/ada");
      assert.equal(
        await page.getByText("This is your own account.").count(),
        2,
      );
      assert.equal(await button(page, "Take administration away").count(), 0);
    },
  );
});

describe("signing in", { concurrency: 4 }, () => {
  inPage("by keyboard, to where one wanted to go", {}, async (page) => {
    await visit(page, "/user/settings/tokens");
    await page.getByRole("main").getByRole("link", { name: "Sign in" }).click();
    await field(page, "Account name").focus();
    await page.keyboard.type("dora");
    await page.keyboard.press("Tab");
    await page.keyboard.type("not the password");
    await page.keyboard.press("Enter");
    await says(page, "The name or the password is wrong.");
    assert.equal(await focusedField(page), "password");
    assert.equal(await field(page, "Account name").inputValue(), "dora");
    await field(page, "Password").fill(PASSWORD);
    await page.keyboard.press("Enter");
    await page.waitForURL("**/user/settings/tokens");
    await says(page, "Your tokens");
  });
});
