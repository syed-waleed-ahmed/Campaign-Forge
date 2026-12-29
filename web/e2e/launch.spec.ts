import { type Page, expect } from "@playwright/test";
import type { Campaign, Content } from "../src/api/client";
import { check, signIn } from "./page";
import { test } from "./server";

/** From the fact sheet to a campaign that is live. */

const BRIEF = {
  product_name: "EcoSip bottle",
  product_description: "A steel bottle that keeps water cold for 24 hours. It costs 29 EUR.",
  target_audience: "Commuters who carry their own water",
  goal: "Orders in the first month",
  tone: "Plain and friendly",
  channels: ["email", "instagram", "google search"],
};

/** What the page would send, for the parts of the journey that another test goes through. */
async function call<T>(page: Page, method: string, path: string, data?: object): Promise<T> {
  const answer = await page.request.fetch(`/api/v2${path}`, {
    method,
    headers: { "X-CF-Client": "test" },
    ...(data ? { data } : {}),
  });
  expect(answer.ok(), `${method} ${path}: ${await answer.text()}`).toBe(true);
  return (await answer.json()) as T;
}

/** A campaign with every text, as the offline demo writes it. */
async function generated(page: Page): Promise<Campaign> {
  const body = { name: "Summer launch", workflow: "full-campaign", brief: BRIEF };
  const { id, revision } = await call<Campaign>(page, "POST", "/campaigns", body);
  await call(page, "POST", `/campaigns/${id}/generate`, { revision });
  let campaign: Campaign;
  do {
    campaign = await call<Campaign>(page, "GET", `/campaigns/${id}`);
  } while (campaign.run?.running);
  return campaign;
}

/** Changes one field of a text, as an edit in another window does. */
async function write(page: Page, campaign: Campaign, title: string, place: string, text: string) {
  const item = campaign.content.find((candidate) => candidate.title === title);
  const path = `/campaigns/${campaign.id}/content/${item?.id ?? title}`;
  const { data, newest_version } = await call<Content>(page, "GET", path);
  const steps = place.split(".");
  const field = steps.pop() ?? "";
  const target = steps.reduce<unknown>((part, step) => (part as Record<string, unknown>)[step], data);
  (target as Record<string, string>)[field] = text;
  await call(page, "POST", `${path}/versions`, { base_version: newest_version, data });
}

async function checkOnPhone(page: Page) {
  await page.setViewportSize({ width: 360, height: 740 });
  await check(page);
  await page.setViewportSize({ width: 1280, height: 800 });
}

test("a new price is put everywhere, and the open points are known before the launch", async ({
  page,
}) => {
  await signIn(page);
  const campaign = await generated(page);
  await write(page, campaign, "Ads", "variants.0.headline", "Bottles in [City]");
  await write(page, campaign, "Ads", "variants.0.description", "Now €29.00. Order yours today.");
  await write(page, campaign, "Email sequence", "emails.1.body", "Hi {first_name}, it is 29 euros.");

  // The price of the brief is known. A newer one is entered, and the texts that have the old one
  // are listed, whatever their notation.
  await page.goto(`/campaigns/${campaign.id}/content`);
  await page.getByRole("link", { name: "Facts" }).click();
  await expect(page.getByRole("heading", { name: "Already known" })).toBeVisible();
  await checkOnPhone(page);
  await page.getByRole("button", { name: "New value for 29 EUR" }).click();
  await page.getByLabel("Name").fill("Price");
  await page.getByLabel("Value", { exact: true }).fill("a lot");
  await page.keyboard.press("Enter");
  await expect(page.getByText(/^Write one price/)).toBeVisible();
  await checkOnPhone(page);
  await page.getByLabel("Value", { exact: true }).fill("35 EUR");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Price is saved. The brief and 2 texts have an older value.")).toBeVisible();
  const old = page.getByRole("region", { name: "Price is now 35 EUR" });
  await expect(old.getByText("€29.00")).toBeVisible();
  await expect(old.getByText("29 euros")).toBeVisible();
  await checkOnPhone(page);
  await old.getByRole("button", { name: "Replace in the brief and 2 texts" }).click();
  await expect(page.getByText("The brief and 2 texts say 35 EUR now.")).toBeVisible();
  await expect(old).toBeHidden();
  await checkOnPhone(page);

  // A new run would write the new price too.
  await page.getByRole("link", { name: "Brief", exact: true }).click();
  await expect(page.getByLabel("Product description")).toHaveValue(/It costs 35 EUR\.$/);

  // Each text has a new version that says where it comes from. A note is dealt with at its field.
  await page.getByRole("link", { name: "Content", exact: true }).click();
  await page.getByRole("link", { name: "Email sequence" }).click();
  await expect(page.getByText("Corrected from the fact sheet").first()).toBeVisible();
  const body = page.getByLabel("Body").nth(1);
  await expect(body).toHaveValue("Hi {first_name}, it is 35 euros.");
  await checkOnPhone(page);
  await page.getByRole("button", { name: "This is a field {first_name}" }).click();
  await expect(page.getByText("{first_name} is marked as right.")).toBeAttached();
  await expect(body).toBeFocused();
  await page.getByRole("button", { name: "Approve version 3" }).click();
  await expect(page.getByText("Version 3 is approved")).toBeVisible();
  await checkOnPhone(page);

  // The launch check names the ad with the gap, and nobody goes live over it without a word.
  await page.getByRole("link", { name: "Launch check" }).click();
  // The styles of the import on the page Results do not reach this page.
  await expect(page.locator(".check")).toHaveCSS("border-top-width", "0px");
  const gap = page.getByRole("listitem").filter({ hasText: /^Ads: Ad 1, headline \[City\]/ });
  await expect(gap).toBeVisible();
  await expect(page.getByText("{first_name}")).toBeHidden();
  await checkOnPhone(page);
  await page.getByRole("button", { name: "Go live" }).click();
  const reason = page.getByLabel(/^Why do you go live with \d+ open points\?$/);
  await expect(reason).toBeFocused();
  await checkOnPhone(page);
  await reason.fill("The ad tool puts the city in.");
  await page.getByRole("button", { name: "Go live" }).click();
  await expect(page.getByRole("heading", { name: "This campaign is active" })).toBeVisible();
  await page.reload();
  await expect(page.getByText("The ad tool puts the city in.")).toBeVisible();
  await expect(page.getByText("Active", { exact: true })).toBeVisible();
  await checkOnPhone(page);

  // All of it is in the history, with the reason, and each text can be opened as it was then.
  await page.getByRole("link", { name: "History" }).click();
  const log = page.getByRole("list", { name: "History, newest first" }).getByRole("listitem");
  await expect(log.first()).toContainText(/Status set to Active with \d+ open points?/);
  await expect(log.first()).toContainText("The ad tool puts the city in.");
  await expect(log.last()).toContainText("Campaign created");
  await expect(log.filter({ hasText: "Fact added: Price, from 29 EUR to 35 EUR" })).toHaveCount(1);
  await expect(log.filter({ hasText: "Corrected from the fact sheet" })).toHaveCount(2);
  await checkOnPhone(page);
  await page.getByRole("link", { name: "Email sequence, version 2" }).click();
  await expect(page.getByText("You are reading version 2 of 3")).toBeVisible();
  await page.goBack();
  await page.goBack();

  // The link of an open point opens the text at the field.
  await gap.getByRole("link").click();
  const headline = page.getByRole("group", { name: "Ad 1", exact: true }).getByLabel("Headline");
  await expect(headline).toBeFocused();
  await expect(headline).toHaveValue("Bottles in [City]");
});
