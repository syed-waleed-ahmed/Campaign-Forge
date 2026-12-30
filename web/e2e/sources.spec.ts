import { type Page, expect } from "@playwright/test";
import type { Campaign } from "../src/api/client";
import { HEADERS, check, json, signIn } from "./page";
import { type Server, test } from "./server";

const INTERVIEW = "I carry two bottles, because the old one leaks in my bag.";

/** The brief of a saved campaign, with its part Sources. */
async function openBrief(page: Page, server: Server) {
  await signIn(page);
  const brief = {
    product_name: "EcoSip bottle",
    product_description: "A steel bottle that keeps water cold for 24 hours.",
    target_audience: "Commuters",
    goal: "Orders",
    tone: "Plain",
    channels: ["email"],
  };
  const { id } = await json<Campaign>(
    page.request.post(`${server.url}/api/v2/campaigns`, {
      headers: HEADERS,
      data: { name: "Summer launch", workflow: "email-sequence", brief },
    }),
  );
  await page.goto(`/campaigns/${id}/brief`);
  const part = page.getByRole("region", { name: "Sources" });
  await expect(part.getByText(/^No sources yet\./)).toBeVisible();
  return { id, part };
}

const approve = (page: Page) => page.getByRole("button", { name: /^Approve and generate/ });

async function generate(page: Page) {
  await page.getByRole("button", { name: "Review the plan" }).click();
  await approve(page).click();
  await expect(page.getByText("Last run completed")).toBeVisible();
}

test("a finding names the source that it rests on, and a changed source runs the steps again", async ({
  page,
  server,
}) => {
  const { id, part } = await openBrief(page, server);
  await check(page);
  await part.getByRole("button", { name: "Add a source" }).click();
  await expect(part.getByLabel("Title")).toBeFocused();
  await check(page);
  await part.getByLabel("Title").fill("Interview with a customer");
  await part.getByLabel("Text", { exact: true }).fill(INTERVIEW);
  await part.getByLabel("Address (optional)").fill("https://example.org/interview");
  await part.getByLabel("Date (optional)").fill("2026-05-03");
  await part.getByRole("button", { name: "Save" }).click();
  await expect(part.getByText("Interview with a customer is saved.")).toBeVisible();
  await expect(part.getByRole("button", { name: "Add a source" })).toBeFocused();
  await expect(part.getByText("57 characters, read whole")).toBeVisible();
  await check(page);

  // The brief goes on from the revision that the source gave the campaign.
  await page.getByLabel("Goal", { exact: true }).fill("Orders in the first month");
  await expect(page.getByText("All changes are saved.")).toBeVisible();
  await generate(page);
  await page.getByRole("link", { name: "Strategy", exact: true }).click();
  const audience = page.locator("section", { hasText: "Audience research" }).first();
  await audience.getByText(/^\d+ claims/).click();
  await expect(audience.getByText(/^Your source "Interview with a customer/).first()).toBeVisible();
  await audience.getByRole("link", { name: "Source 1" }).first().click();
  await expect(
    audience.getByRole("link", { name: "Interview with a customer (2026-05-03)" }),
  ).toHaveAttribute("href", "https://example.org/interview");
  await check(page);

  await page.goto(`/campaigns/${id}/plan`);
  await expect(page.getByText("Nothing to write")).toBeVisible();
  await page.getByRole("link", { name: "Brief", exact: true }).click();
  await part.getByRole("button", { name: "Edit Interview with a customer" }).click();
  await part.getByLabel("Text", { exact: true }).fill(`${INTERVIEW} And it is heavy.`);
  await part.getByRole("button", { name: "Save" }).click();
  await expect(part.getByText("Interview with a customer is saved.")).toBeVisible();
  await page.getByRole("link", { name: "Strategy", exact: true }).click();
  await expect(page.getByText("These findings answer older sources")).toBeVisible();
  await page.getByRole("link", { name: "Content", exact: true }).click();
  await expect(page.getByText("2 texts were written for older sources")).toBeVisible();
  await expect(page.getByText("Older sources", { exact: true }).first()).toBeVisible();
  await check(page);
  await page.getByRole("link", { name: "Plan a new run" }).click();
  await expect(page.getByRole("row", { name: /^Audience research/ })).toContainText("Runs");
  await expect(page.locator(".outcome")).toContainText("WritesEmail sequence and core copy");

  // The words of the first run are right again, so nothing has to run.
  await page.getByRole("link", { name: "Brief", exact: true }).click();
  await part.getByRole("button", { name: "Edit Interview with a customer" }).click();
  await part.getByLabel("Text", { exact: true }).fill(INTERVIEW);
  await part.getByRole("button", { name: "Save" }).click();
  await expect(part.getByText("Interview with a customer is saved.")).toBeVisible();
  await page.getByRole("button", { name: "Review the plan" }).click();
  await expect(page.getByText("Nothing to write")).toBeVisible();

  await page.getByRole("link", { name: "History", exact: true }).click();
  await expect(page.getByText("Source added: Interview with a customer")).toBeVisible();
  await expect(page.getByText("Source changed: Interview with a customer")).toHaveCount(2);
});

test("a file is read in the browser, and a long one says what is cut, on a phone", async ({
  page,
  server,
}) => {
  await page.setViewportSize({ width: 360, height: 740 });
  const { part } = await openBrief(page, server);
  await part.getByRole("button", { name: "Add a source" }).click();
  const file = (name: string, text: string) => ({
    name,
    mimeType: "text/plain",
    buffer: Buffer.from(text),
  });
  const choose = part.getByLabel(/^Text file/);
  await choose.setInputFiles(file("Survey.pdf", "\u0000"));
  await expect(part.getByText(/^Survey\.pdf is not a text file in UTF-8\./)).toBeVisible();
  await choose.setInputFiles(file("Survey May.md", "Cold water. ".repeat(1000)));
  await expect(part.getByText("The text is from Survey May.md.")).toBeVisible();
  await expect(part.getByLabel("Title")).toHaveValue("Survey May");
  await expect(
    part.getByText(/^This text is longer than the 6,000 bytes that a request has room for\./),
  ).toBeVisible();
  await check(page);

  // Not saved yet, so leaving asks.
  await page.getByRole("link", { name: "Facts", exact: true }).click();
  await expect(page.getByText("The source that you entered is not saved.")).toBeVisible();
  await page.getByRole("button", { name: "Stay" }).click();
  await part.getByRole("button", { name: "Save" }).click();
  // The line that names it in a request, "Survey May - user:Survey May", takes 28 of the 6,000.
  await expect(part.getByText("Only the first 5,972 of 11,999 characters are read")).toBeVisible();
  await check(page);

  await part.getByRole("button", { name: "Remove Survey May" }).click();
  await check(page);
  await page.getByRole("button", { name: "Remove it" }).click();
  await expect(part.getByText("Survey May is removed.")).toBeVisible();
  await expect(part.getByText(/^No sources yet\./)).toBeVisible();
  await expect(part.getByRole("heading", { name: "Sources" })).toBeFocused();
});

test("a source that was changed in another window is not overwritten", async ({ page, server }) => {
  const { id, part } = await openBrief(page, server);
  const url = `${server.url}/api/v2/campaigns/${id}/sources`;
  const source = { title: "Survey", text: "Cold water." };
  const { sources } = await json<{ sources: { id: string }[] }>(
    page.request.post(url, { headers: HEADERS, data: source }),
  );
  await page.reload();
  await part.getByRole("button", { name: "Edit Survey" }).click();
  await part.getByLabel("Text", { exact: true }).fill("Warm water.");
  await page.request.put(`${url}/${sources[0]?.id ?? ""}`, {
    headers: HEADERS,
    data: { ...source, title: "Survey in May", revision: 1 },
  });
  await part.getByRole("button", { name: "Save" }).click();
  await expect(part.getByText("This source was changed after you opened it")).toBeVisible();
  await expect(part.getByLabel("Text", { exact: true })).toHaveValue("Warm water.");
  await check(page);
  await part.getByRole("button", { name: "Drop mine" }).click();
  await expect(part.getByText("Survey in May", { exact: true })).toBeVisible();
});
