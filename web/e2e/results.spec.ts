import { readFile } from "node:fs/promises";
import { type Page, expect } from "@playwright/test";
import { check as checkPage, signIn } from "./page";
import { test } from "./server";

/** What an export of an ad tool can look like: a sum row, a cell with a tag, a gap. */
const WEEK = [
  "Day,Channel,utm_content,Impressions,Clicks,Conversions,Spend",
  "2026-12-31,Facebook,ads-1-v1,1000,20,2,10.00",
  "2027-01-01,Facebook,ads-1-v1,1000,30,3,15.00",
  "2027-01-01,<b>Newsletter</b>,,500,40,,",
  "Total,,,2500,90,5,25.00",
].join("\n");

const csv = (name: string, text: string) => ({
  name,
  mimeType: "text/csv",
  buffer: Buffer.from(text),
});

/** The shared check, and the width of the same page on a phone. */
async function check(page: Page) {
  await checkPage(page);
  const size = page.viewportSize();
  if (!size) return;
  await page.setViewportSize({ width: 360, height: 740 });
  const tooWide = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(tooWide).toBeLessThanOrEqual(0);
  await page.setViewportSize(size);
}

/** A full campaign with its ads, posts and emails written by the offline demo. */
async function generated(page: Page) {
  await signIn(page);
  await page.goto("/campaigns/new/brief");
  await page.getByLabel("Campaign name").fill("Summer launch");
  await page.getByLabel("Type").selectOption({ label: "Full campaign" });
  await page.getByLabel("Product name", { exact: true }).fill("EcoSip bottle");
  await page.getByLabel("Product description", { exact: true }).fill("A steel bottle for water.");
  await page.getByLabel("Audience", { exact: true }).fill("Commuters");
  await page.getByLabel("Goal", { exact: true }).fill("Orders in the first month");
  await page.getByLabel("Tone", { exact: true }).fill("Plain");
  await page.getByLabel("Facebook", { exact: true }).check();
  await page.getByLabel("Email", { exact: true }).check();
  await page.getByRole("button", { name: "Review the plan" }).click();
  await page.getByRole("button", { name: /^Approve and generate/ }).click();
  await expect(page.getByText("Last run completed")).toBeVisible({ timeout: 60_000 });
}

test("results are imported after a look at them, counted, and deleted", async ({ page }) => {
  await generated(page);
  await page.getByRole("link", { name: "Results", exact: true }).click();
  await expect(page.getByRole("heading", { name: "No results yet" })).toBeVisible();
  await check(page);

  // The links that make a report able to name a text.
  await page.getByLabel("Landing page").fill("https://example.com/bottle?size=1");
  await page.getByRole("button", { name: "Make the links" }).click();
  await page.getByText(/links for the newest texts$/).click();
  await expect(page.getByText(/^https:\/\/example\.com\/bottle\?size=1&utm_source=.*utm_content=ads-1-v1$/)).toBeVisible();

  // Nothing is saved before the user has seen what was understood.
  const file = page.getByLabel("CSV file");
  await file.setInputFiles(csv("week.csv", WEEK));
  await expect(page.getByRole("heading", { name: "Check week.csv" })).toBeFocused();
  await expect(page.getByText("3 rows, 31 Dec 2026 to 1 Jan 2027.")).toBeVisible();
  await expect(page.getByText("1 row is left out")).toBeVisible();
  await expect(page.getByText("<b>Newsletter</b>")).toBeVisible();
  await check(page);
  await page.getByRole("button", { name: "Do not save" }).click();
  await expect(page.getByRole("heading", { name: "No results yet" })).toBeVisible();

  await file.setInputFiles(csv("week.csv", WEEK));
  await page.getByRole("button", { name: "Save 3 rows" }).click();
  await expect(page.getByText("3 rows of week.csv saved.")).toBeVisible();
  const channels = page.getByRole("region", { name: "Results by channel" });
  // 50 clicks on 2,000 impressions, 25.00 for 50 clicks and for 5 conversions.
  const facebook = channels.getByRole("row", { name: /^Facebook/ });
  await expect(facebook).toContainText("2,000");
  await expect(facebook).toContainText("2.5%");
  await expect(facebook).toContainText("0.50");
  await expect(facebook).toContainText("5.00");
  await page.getByLabel("Number", { exact: true }).selectOption({ label: "Conversions" });
  await page.getByLabel("At least").fill("10");
  await page.getByRole("button", { name: "Set the target" }).click();
  // The newsletter has no number of conversions, so the campaign has none either.
  await expect(page.getByRole("row", { name: /^Conversions at least 10/ })).toContainText("No data");
  // It has no spend either, but Facebook alone is over this target.
  await page.getByLabel("Number", { exact: true }).selectOption({ label: "Spend" });
  await page.getByLabel("At most").fill("20");
  await page.getByRole("button", { name: "Set the target" }).click();
  const spend = page.getByRole("row", { name: /^Spend at most 20.00/ });
  await expect(spend).toContainText("At least 25.00");
  await expect(spend).toContainText("Spend is missing for <b>Newsletter</b>");
  await expect(spend).toContainText("Over");
  await expect(page.getByText(/^1 of 2 days has rows from fewer channels/)).toBeVisible();
  await page.getByText("Every day as a table").click();
  await expect(page.getByText("1 of 2 channels")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Size of a test" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Size for each variant" })).toBeHidden();
  await check(page);
  await page.getByText(/^What each variant needs/).click();
  await expect(page.getByRole("region", { name: "Size for each variant" })).toBeVisible();
  await check(page);

  await file.setInputFiles(csv("the same again.csv", WEEK));
  await expect(page.getByText("These numbers are here already")).toBeVisible();
  await page.getByRole("button", { name: "Close" }).click();

  await page.getByRole("button", { name: "Delete week.csv" }).click();
  await check(page);
  await page.getByRole("button", { name: "Delete the import" }).click();
  await expect(page.getByText("week.csv was deleted.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "No results yet" })).toBeVisible();

  // The numbers are gone, and the history says that they were there.
  await page.getByRole("link", { name: "History", exact: true }).click();
  const log = page.getByRole("list", { name: "History, newest first" }).getByRole("listitem");
  await expect(log.nth(0)).toContainText("Import deleted: week.csv");
  await expect(log.nth(1)).toContainText("Results imported: week.csv");
  await check(page);
});

test("a file that cannot be read is refused with the reason", async ({ page }) => {
  await generated(page);
  await page.getByRole("link", { name: "Results", exact: true }).click();
  const file = page.getByLabel("CSV file");
  await file.setInputFiles(csv("list.csv", "Name,City\nAnna,Rome"));
  await expect(page.getByText("This file cannot be imported")).toBeVisible();
  await check(page);
  await file.setInputFiles(csv("huge.csv", `${WEEK}\n${"x".repeat(3_000_000)}`));
  await expect(page.getByText(/over the limit/)).toBeVisible();
  await file.setInputFiles(csv("us.csv", "Day,Channel,Clicks\n03/04/2026,Facebook,3"));
  await page.getByRole("button", { name: "4 Mar 2026" }).click();
  await expect(page.getByText("1 row, 4 Mar 2026.")).toBeVisible();
});

test("the calendar lists every post and email, and the files can be downloaded", async ({
  page,
}) => {
  await generated(page);
  const calendar = page.getByRole("link", { name: "Calendar", exact: true });
  await calendar.click();
  const weeks = page.getByRole("region", { name: "Posts and emails by week" });
  await expect(weeks.getByRole("cell").first()).toContainText("Day 1");
  await expect(weeks.getByRole("cell").first()).toContainText("Email 1");
  await check(page);

  // With a first day there are real days, and a file for a calendar program.
  await page.getByRole("link", { name: "Enter the dates" }).click();
  await page.getByLabel("First day").fill("2027-01-04");
  await page.getByRole("button", { name: "Save the dates" }).click();
  await expect(page.getByText("The dates are saved.")).toBeVisible();
  await calendar.click();
  await expect(weeks.getByRole("cell").first().getByRole("time")).toHaveText("4 Jan");
  await check(page);
  await page.getByRole("button", { name: "List" }).click();
  await expect(page.getByRole("heading", { name: /4.*2027 Day 1$/ })).toBeVisible();
  await expect(weeks).toBeHidden();
  await check(page);
  const saving = page.waitForEvent("download");
  await page.getByRole("link", { name: /iCalendar/ }).click();
  const entries = await readFile(await (await saving).path(), "utf8");
  expect(entries).toContain("DTSTART;VALUE=DATE:20270104");
  expect(entries).toContain("SUMMARY:Not approved: ");
  await page.getByRole("listitem").filter({ hasText: "Email 1" }).last().getByRole("link").click();
  await expect(page.getByRole("heading", { name: "Email 1" })).toBeVisible();

  await page.getByRole("link", { name: "Content", exact: true }).click();
  await check(page);
  const starting = page.waitForEvent("download");
  await page.getByRole("link", { name: "Social calendar (CSV)" }).click();
  const download = await starting;
  expect(download.suggestedFilename()).toMatch(/^summer-launch-social-calendar\.csv$/);
  expect(await readFile(await download.path(), "utf8")).toContain("Written by");
});
