import { type Locator, type Page, expect } from "@playwright/test";
import { check, generated } from "./page";
import { type Visit, test } from "./server";

/** The day so many days ago, as the browser has it. */
function day(ago: number): string {
  const then = new Date();
  then.setDate(then.getDate() - ago);
  const parts = [then.getFullYear(), then.getMonth() + 1, then.getDate()];
  return parts.map((part) => String(part).padStart(2, "0")).join("-");
}

const VISITS: Visit[] = [
  [day(3), "summer-launch", "ads-1-v1", 12, 2],
  [day(2), "summer-launch", "ads-1-v1", 20, 5],
  [day(2), "Summer-Launch", "email-1-v1", 1000, 40],
  [day(2), "summer-launch", "ads-99-v1", 4, 0],
  [day(2), "summer-launch", "", 3, 1],
  // An earlier name of the campaign, and links that somebody else made.
  [day(3), "spring-launch", "ads-1-v1", 7, 1],
  [day(2), "black-friday", "banner", 900, 90],
];

test.use({ visits: { all: VISITS } });

/** The table shows all of its columns. Both widths are rounded, so they can differ by one. */
async function isWhole(table: Locator) {
  const hidden = await table.evaluate((frame) => frame.scrollWidth - frame.clientWidth);
  expect(hidden).toBeLessThanOrEqual(1);
}

/** The same page on a phone. */
async function checkBoth(page: Page) {
  await check(page);
  const size = page.viewportSize();
  if (!size) return;
  await page.setViewportSize({ width: 360, height: 740 });
  await check(page);
  await page.setViewportSize(size);
}

test("visits of tagged links come in from Google Analytics after a look at them", async ({
  page,
}) => {
  await generated(page);
  await page.getByRole("link", { name: "Results", exact: true }).click();
  const google = page.getByRole("region", { name: "Google Analytics", exact: true });
  // The campaign is from today, so the usual period is yesterday, and there was no visit then.
  await google.getByRole("button", { name: "Get results" }).click();
  await expect(google.getByText(/^No visit came through a link of a text/)).toBeVisible();
  await checkBoth(page);
  await google.getByRole("button", { name: "Close" }).click();

  await google.getByLabel("From").fill(day(3));
  await google.getByRole("button", { name: "Get results" }).click();
  await expect(page.getByRole("heading", { name: "Check Google Analytics" })).toBeFocused();
  await expect(google.getByText(/^3 rows, .*: 1,032 visits and 47 key events\./)).toBeVisible();
  await expect(google.getByText(/^4 visits: .* ads-99-v1\.$/)).toBeVisible();
  await expect(google.getByText(/^3 visits: .* no text in utm_content\.$/)).toBeVisible();
  // Somebody with a key does not hear of the other names in the property.
  await expect(page.getByText(/spring-launch|black-friday/)).toHaveCount(0);
  // The server has keys for the API, so it can have the links of somebody else in its numbers.
  await expect(google.getByText(/^Everyone who uses this server reads the same/)).toBeVisible();
  await google.getByText("2 texts with visits").click();
  await isWhole(google.getByRole("region", { name: "Texts in Google Analytics" }));
  const seen = google.getByRole("region", { name: "Check Google Analytics" });
  const gap = await seen.evaluate((shown) => {
    const form = shown.previousElementSibling;
    return form ? shown.getBoundingClientRect().top - form.getBoundingClientRect().bottom : 0;
  });
  expect(gap).toBeGreaterThanOrEqual(10);
  await checkBoth(page);

  // Links that were published under an earlier name of the campaign.
  await google.getByText("Name in the links: summer-launch").click();
  await google.getByLabel("Names in utm_campaign").fill("summer-launch, Spring Launch!");
  await google.getByRole("button", { name: "Get results for these names" }).click();
  await expect(google.getByText(/1,039 visits and 48 key events/)).toBeVisible();
  await expect(google.getByText(/^Name in the links: .* and spring-launch$/)).toBeVisible();
  await google.getByRole("button", { name: "Save 3 rows" }).click();
  await expect(page.getByText("3 rows of Google Analytics saved.")).toBeVisible();
  const channels = page.getByRole("region", { name: "Results by channel" });
  // The texts of the demo have the channel in small letters, and the file below has not.
  const facebook = channels.getByRole("row", { name: /^facebook/i });
  await expect(facebook).toContainText("39");
  await expect(channels.getByRole("row", { name: /^Email/ })).toContainText("1,000");
  await expect(channels.getByRole("columnheader", { name: "Impressions" })).toHaveCount(0);
  await expect(page.getByText(/was not final yet/)).toBeVisible();

  // What a channel says of itself stands beside the visits, and is not added to them.
  await page.getByLabel("CSV file").setInputFiles({
    name: "ads.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(`Day,Channel,utm_content,Impressions,Clicks\n${day(2)},Facebook,ads-1-v1,2000,50`),
  });
  await isWhole(page.getByRole("region", { name: "Channels in ads.csv" }));
  await page.getByRole("button", { name: "Save 1 row" }).click();
  await expect(page.getByText(/from 1 imported file and Google Analytics\./)).toBeVisible();
  await expect(facebook).toContainText("50");
  await expect(facebook).toContainText("39");
  await checkBoth(page);

  // The same numbers are not saved twice. They can be deleted and got again.
  await google.getByLabel("From").fill(day(3));
  await google.getByRole("button", { name: "Get results" }).click();
  await expect(google.getByText("These numbers are here already")).toBeVisible();
  await google.getByRole("button", { name: "Close" }).click();
  await page.getByRole("button", { name: /^Delete Google Analytics/ }).click();
  await page.getByRole("button", { name: "Delete the import" }).click();
  await expect(page.getByText(/^Google Analytics, .* was deleted\.$/)).toBeVisible();
  await expect(channels.getByRole("columnheader", { name: "Visits" })).toHaveCount(0);

  await page.goto("/settings");
  await expect(page.getByText("Google Analytics is set up")).toBeVisible();
  await check(page);
});
