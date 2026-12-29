import AxeBuilder from "@axe-core/playwright";
import { type Page, expect } from "@playwright/test";
import { KEY, type Server, test } from "./server";

const BRIEF = {
  "Product name": "EcoSip bottle",
  "Product description": "A steel bottle that keeps water cold for 24 hours. It costs 29 euros.",
  Audience: "Commuters who carry their own water",
  Goal: "Orders in the first month",
  Tone: "Plain and friendly",
};

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("API key").fill(KEY);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Campaigns", exact: true })).toBeVisible();
}

/** A campaign with a complete brief, at its plan. */
async function writeBrief(page: Page, name = "Summer launch") {
  await page.goto("/campaigns/new/brief");
  await page.getByLabel("Campaign name").fill(name);
  await page.getByLabel("Type").selectOption({ label: "Email sequence" });
  for (const [label, text] of Object.entries(BRIEF)) {
    await page.getByLabel(label, { exact: true }).fill(text);
  }
  await page.getByLabel("Email", { exact: true }).check();
  await page.getByRole("button", { name: "Review the plan" }).click();
  await expect(page.getByRole("heading", { name: "Approve" })).toBeVisible();
}

async function generate(page: Page) {
  await page.getByRole("button", { name: /^Approve and generate/ }).click();
}

/** The editor of a campaign whose emails were just generated. */
async function openEmails(page: Page) {
  await writeBrief(page);
  await generate(page);
  await expect(page.getByText("Last run completed")).toBeVisible();
  await page.getByRole("link", { name: "Email sequence" }).click();
  await expect(page.getByRole("heading", { name: "Email 1" })).toBeVisible();
}

const subject = (page: Page) => page.getByLabel("Subject line").first();
const saved = (page: Page, version: number) =>
  page.getByRole("link", { name: `Version ${version}`, exact: true });

/** WCAG 2.2 AA as far as a program can tell, and no page that is wider than its window. */
async function check(page: Page) {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    const { violations } = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
      .analyze();
    expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join("\n")}`)).toEqual([]);
  }
  const tooWide = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(tooWide).toBeLessThanOrEqual(0);
}

test("a draft is saved while it is written and survives leaving", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByLabel("API key")).toBeVisible();
  await check(page);
  await signIn(page);
  await expect(page.getByText("No campaigns yet")).toBeVisible();
  await check(page);
  await page.getByRole("link", { name: "New campaign" }).click();

  // The first save gives the campaign its address. The focus stays where the user types.
  const goal = page.getByLabel("Goal", { exact: true });
  await goal.fill("More");
  await expect(page.getByText("All changes are saved.")).toBeVisible();
  await expect(page).toHaveURL(/\/campaigns\/(?!new)[^/]+\/brief$/);
  await expect(goal).toBeFocused();
  await goal.pressSequentially(" orders");
  // Left before the pause after which it saves, and back while a slow server still saves.
  await page.route("**/api/v2/campaigns/*", async (route) => {
    if (route.request().method() === "PATCH") await new Promise((done) => setTimeout(done, 1500));
    await route.continue();
  });
  await page.getByRole("link", { name: "Campaign Forge" }).click();
  await page.getByRole("link", { name: "Untitled campaign" }).click();
  await expect(goal).toHaveValue("More orders");

  await page.getByRole("button", { name: "Review the plan" }).click();
  await expect(page.getByText("The plan needs a complete brief")).toBeVisible();
  await check(page);
});

test("a brief that cannot be saved is not lost without a word", async ({ page, server }) => {
  await signIn(page);
  await writeBrief(page);
  await page.getByRole("link", { name: "Brief" }).click();
  await server.stop();
  const goal = page.getByLabel("Goal", { exact: true });
  await goal.fill("Written while the server was away");
  await expect(page.getByText(/^Not saved\. The server does not answer/)).toBeVisible();
  await check(page);
  await page.getByRole("link", { name: "Plan" }).click();
  await page.getByRole("button", { name: "Stay" }).click();
  await server.start();
  await page.getByRole("button", { name: "Review the plan" }).click();
  await expect(page.getByRole("heading", { name: "Approve" })).toBeVisible();
  await page.getByRole("link", { name: "Brief" }).click();
  await expect(goal).toHaveValue("Written while the server was away");
});

test("two windows cannot overwrite each other's brief", async ({ page, context }) => {
  await signIn(page);
  await writeBrief(page);
  await page.getByRole("link", { name: "Brief" }).click();
  const other = await context.newPage();
  await other.goto(page.url());
  await other.getByLabel("Tone", { exact: true }).fill("Serious");
  await expect(other.getByText("All changes are saved.")).toBeVisible();

  await page.getByLabel("Goal", { exact: true }).fill("Newsletter sign-ups");
  await expect(page.getByText("This campaign was changed in another window")).toBeVisible();
  await check(page);
  await page.getByRole("button", { name: "Use the saved one" }).click();
  await expect(page.getByLabel("Tone", { exact: true })).toHaveValue("Serious");
  await expect(page.getByLabel("Goal", { exact: true })).toHaveValue(BRIEF.Goal);
});

test("a run goes on while the page is loaded again, and after the server was killed", async ({
  page,
  server,
}) => {
  await signIn(page);
  await writeBrief(page);
  await check(page);
  server.hold();
  await generate(page);
  await expect(page.getByText(/^Generating/)).toBeVisible();
  await page.reload();
  await expect(page.getByText(/^Generating/)).toBeVisible();
  await check(page);

  await restart(server);
  await page.reload();
  await expect(page.getByText("The server stopped during this run.")).toBeVisible();
  await check(page);
  await page.getByRole("button", { name: "Resume" }).click();
  await expect(page.getByText("Last run completed")).toBeVisible();
  await expect(page.getByRole("link", { name: "Email sequence" })).toBeVisible();
  await check(page);
});

async function restart(server: Server) {
  await server.stop();
  server.release();
  await server.start();
}

test("an email is edited, compared, restored and exported", async ({ page, server }) => {
  await signIn(page);
  await openEmails(page);
  await check(page);
  const first = await subject(page).inputValue();

  // Over the limit: said at once, and not sent.
  await subject(page).fill("a".repeat(151));
  await expect(page.getByText("1 character over the limit of 150")).toBeVisible();
  await page.getByRole("button", { name: "Save as version 2" }).click();
  await expect(subject(page)).toBeFocused();
  await check(page);
  await expect(saved(page, 2)).toBeHidden();

  // Leaving with a change asks first.
  await page.getByRole("link", { name: "All texts" }).click();
  await expect(page.getByRole("dialog", { name: "Leave without saving?" })).toBeVisible();
  await check(page);
  await page.keyboard.press("Escape");

  await subject(page).fill("Cold water until the evening");
  await page.getByLabel("What did you change? (optional)").fill("Shorter subject");
  await page.keyboard.press("Control+s");
  await expect(saved(page, 2)).toBeVisible();
  await expect(page.getByText("Shorter subject")).toBeVisible();

  await page.getByRole("link", { name: "Compare version 1 with 2" }).click();
  await expect(page.locator("ins")).toContainText(["blue and underlined", /Cold water/]);
  await expect(page.getByRole("heading", { name: "Email 1, subject" })).toBeVisible();
  await check(page);
  await page.getByRole("link", { name: "Close" }).click();
  await expect(subject(page)).toHaveValue("Cold water until the evening");

  await page.getByRole("link", { name: "Version 1", exact: true }).click();
  await page.getByRole("button", { name: "Restore this version" }).click();
  await expect(saved(page, 3)).toBeVisible();
  await expect(subject(page)).toHaveValue(first);
  // The button is gone, but the focus is not lost.
  await expect(page.getByRole("heading", { name: "Email sequence" })).toBeFocused();

  // Everything is still there after a restart, and the session too.
  await restart(server);
  await page.reload();
  await expect(subject(page)).toHaveValue(first);
  await page.getByRole("link", { name: "Version 2", exact: true }).click();
  await expect(page.getByText("Cold water until the evening").first()).toBeVisible();
  await check(page);

  await page.getByRole("link", { name: "All texts" }).click();
  for (const format of ["Markdown", "HTML", "JSON"]) {
    const [file] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("link", { name: format }).click(),
    ]);
    const content = await (await file.createReadStream()).toArray();
    expect(Buffer.concat(content as Buffer[]).toString()).toContain(first);
  }

  // A text without an editor can be read.
  await page.getByRole("link", { name: "Core copy" }).click();
  await expect(page.getByRole("article")).toBeVisible();
  await check(page);
});

test("an edit of an older version is not lost and overwrites nothing", async ({
  page,
  context,
}) => {
  await signIn(page);
  await openEmails(page);
  const other = await context.newPage();
  await other.goto(page.url());
  await subject(other).fill("From the other window");
  await other.getByRole("button", { name: "Save as version 2" }).click();
  await expect(saved(other, 2)).toBeVisible();

  await subject(page).fill("From this window");
  await page.getByRole("button", { name: "Save as version" }).click();
  await expect(page.getByText("Version 2 was saved after you started")).toBeVisible();
  await expect(subject(page)).toHaveValue("From this window");
  await check(page);
  await page.getByRole("link", { name: "Read version 2" }).click();
  await expect(page.getByRole("article")).toContainText("From the other window");
  await page.getByRole("link", { name: "Back to your changes" }).click();
  await expect(subject(page)).toHaveValue("From this window");
  await page.getByRole("button", { name: "Save mine as version 3" }).click();
  await expect(saved(page, 3)).toBeVisible();
  await expect(saved(page, 2)).toBeVisible();
});

test("the whole path fits a phone and needs no mouse", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await signIn(page);
  await writeBrief(page);
  await check(page);
  await page.getByRole("button", { name: /^Approve and generate/ }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Last run completed")).toBeVisible();
  await check(page);
  await page.getByRole("link", { name: "Email sequence" }).focus();
  await page.keyboard.press("Enter");
  // A new page has the focus, so the next Tab goes to its first link.
  await expect(page.getByRole("main")).toBeFocused();
  await subject(page).focus();
  await page.keyboard.press("Control+a");
  await page.keyboard.type("Written on a phone");
  await check(page);
  await page.keyboard.press("Control+s");
  await expect(saved(page, 2)).toBeVisible();
  await page.goto("/");
  await expect(page.getByRole("link", { name: "Summer launch" })).toBeVisible();
  await check(page);
});
