import { type Page, expect } from "@playwright/test";
import { check, signIn } from "./page";
import { test } from "./server";

/** The optional fields of the brief: saved, opened again, used, and seen at the text. */

const BRIEF = {
  "Product name": "EcoSip bottle",
  "Product description": "A steel bottle that keeps water cold for 24 hours. It costs 29 euros.",
  Audience: "Commuters who carry their own water",
  Goal: "Orders in the first month",
  Tone: "Plain and friendly",
};

/** The brief of a new campaign that writes emails, with the optional fields open. */
async function openBrief(page: Page) {
  await signIn(page);
  await page.getByRole("link", { name: "New campaign" }).click();
  await page.getByLabel("Type").selectOption({ label: "Email sequence" });
  for (const [label, text] of Object.entries(BRIEF)) {
    await page.getByLabel(label, { exact: true }).fill(text);
  }
  await page.getByLabel("Email", { exact: true }).check();
  await page.getByText("Language, budget and more (optional)").focus();
  await page.keyboard.press("Enter");
  await expect(language(page)).toBeVisible();
}

const language = (page: Page) => page.getByLabel("Language of the texts");
const messages = (page: Page) => page.getByLabel("Key messages");
const exclusions = (page: Page) => page.getByLabel("Must not be said");

async function openEmails(page: Page) {
  await page.getByRole("button", { name: "Review the plan" }).click();
  await page.getByRole("button", { name: /^Approve and generate/ }).click();
  await expect(page.getByText("Last run completed")).toBeVisible();
  await page.getByRole("link", { name: "Email sequence" }).click();
  await expect(page.getByRole("heading", { name: "Email 1" })).toBeVisible();
}

test("the optional fields are kept, used and checked in the text", async ({ page }) => {
  await openBrief(page);
  // The styles of the options for a text do not reach this box.
  const box = page.locator("details", { hasText: "Language, budget and more" });
  await expect(box).toHaveCSS("display", "block");
  await language(page).selectOption({ label: "English (United Kingdom)" });
  await page.getByLabel("Main objective").selectOption({ label: "Sales" });
  await page.getByLabel("Budget").fill("5.5");
  await expect(page.getByText("Write a whole number, such as 12 or 5000")).toBeVisible();
  await check(page);
  await page.getByLabel("Budget").fill("5,000");
  await page.getByLabel("Duration in weeks").fill("1");
  await messages(page).fill("Free returns for 30 days\nMade in Turin");
  await exclusions(page).fill("cheap");
  await expect(page.getByText("All changes are saved.")).toBeVisible();
  await check(page);

  await page.reload();
  await expect(language(page)).toHaveValue("en-GB");
  await expect(page.getByLabel("Budget")).toHaveValue("5000");
  await expect(messages(page)).toHaveValue("Free returns for 30 days\nMade in Turin");
  await expect(exclusions(page)).toHaveValue("cheap");

  await openEmails(page);
  // No email is sent after the one week of the campaign.
  const days = page.getByLabel("Sent on day");
  for (const day of await days.all()) expect(Number(await day.inputValue())).toBeLessThan(7);

  await page
    .getByLabel("Body")
    .first()
    .fill("Not cheap, but save 40% today. Free returns for 30 days.");
  // All of this is said before the text is saved.
  const notes = page.getByRole("region", { name: "To check (3)" });
  await expect(notes).toContainText("Email 1, body");
  await expect(page.getByText("Your brief says not to say this.")).toBeVisible();
  await expect(page.getByText(/lowest price of the 30 days before/)).toBeVisible();
  await expect(page.getByText(/is in neither the brief nor the fact sheet/)).toBeVisible();
  const found = page.getByRole("region", { name: "Key messages" });
  await expect(found).toContainText("Word for word in: Email 1, body.");
  await expect(found).toContainText("Not found word for word.");
  await check(page);
  await page.getByRole("button", { name: "Save as version 2" }).click();
  await expect(page.getByText(/^Version 2\. /)).toBeVisible();

  // The brief changes its mind, and the note is gone.
  await page.getByRole("link", { name: "Brief", exact: true }).click();
  await exclusions(page).fill("");
  await expect(page.getByText("All changes are saved.")).toBeVisible();
  await page.getByRole("link", { name: "Content", exact: true }).click();
  await page.getByRole("link", { name: "Email sequence" }).click();
  await expect(page.getByRole("region", { name: "To check (2)" })).toBeVisible();
});

test("a language without word rules is never called checked", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await openBrief(page);
  await language(page).selectOption({ label: "German" });
  await expect(page.getByText(/no word rules for German/)).toBeVisible();
  await check(page);
  await openEmails(page);
  const unchecked = page.getByRole("region", { name: "Claims not checked" });
  await expect(unchecked).toContainText("There are no word rules for German.");
  await expect(unchecked).toContainText("Read its claims yourself before you publish it.");
  await expect(page.getByLabel("Body").first()).toHaveAttribute("lang", "de");
  await expect(page.getByLabel(/^Purpose/).first()).not.toHaveAttribute("lang");
  await check(page);
});

test("the assistant proposes another language, and new options are in it", async ({ page }) => {
  await openBrief(page);
  await expect(page.getByText("All changes are saved.")).toBeVisible();
  await openEmails(page);
  const link = (name: string) => page.getByRole("link", { name, exact: true });
  await link("Brief").click();
  await page.getByRole("button", { name: "Assistant" }).click();
  await page.getByLabel("Your message").fill("Change the language to it");
  await page.keyboard.press("Control+Enter");
  const change = page.getByRole("region", { name: "Change the brief" });
  await expect(change.getByText("Language of the texts")).toBeVisible();
  await expect(change.getByText("(empty)")).toBeVisible();
  await expect(change.locator("ins")).toHaveText("Italian");
  await check(page);
  await change.getByRole("button", { name: "Apply" }).click();
  await expect(change.getByText("Applied.")).toBeVisible();
  await expect(language(page)).toHaveValue("it");
  await page.getByRole("button", { name: "Assistant" }).click();

  await link("Content").click();
  await link("Email sequence").click();
  await page.getByRole("button", { name: "Ask for a change" }).click();
  await page.getByLabel("Part", { exact: true }).selectOption({ index: 2 });
  await page.getByLabel("Field", { exact: true }).selectOption({ label: "Subject line" });
  await page.getByRole("button", { name: "Show 3 options" }).click();
  const offer = page.getByRole("region", { name: "Options for email 1, subject line" });
  await expect(offer.locator("[lang=it]").first()).toHaveText(/^Simulated 1/);
  await check(page);
  // The other emails are still the old ones, so the text does not say that it is Italian.
  await offer.getByRole("button", { name: "Use option 1" }).click();
  await expect(page.getByLabel("Subject line", { exact: true }).first()).toHaveValue(/^Simulated 1/);
  await expect(page.locator("main form [lang=it]")).toHaveCount(0);
});
