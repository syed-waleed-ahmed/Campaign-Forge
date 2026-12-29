import AxeBuilder from "@axe-core/playwright";
import { type Page, expect } from "@playwright/test";
import type { Campaign, Content } from "../src/api/client";
import { KEY, test } from "./server";

/** From the fact sheet to a campaign that is live. */

const BRIEF = {
  product_name: "EcoSip bottle",
  product_description: "A steel bottle that keeps water cold for 24 hours. It costs 29 EUR.",
  target_audience: "Commuters who carry their own water",
  goal: "Orders in the first month",
  tone: "Plain and friendly",
  channels: ["email", "instagram", "google search"],
};

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("API key").fill(KEY);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Campaigns", exact: true })).toBeVisible();
}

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

/** WCAG 2.2 AA as far as a program can tell, in both schemes, and no page wider than a phone. */
async function check(page: Page) {
  await page.setViewportSize({ width: 360, height: 740 });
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
  await page.setViewportSize({ width: 1280, height: 800 });
}

test("a new price is put in every text, and the open points are known before the launch", async ({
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
  await check(page);
  await page.getByRole("button", { name: "New value for 29 EUR" }).click();
  await page.getByLabel("Name").fill("Price");
  await page.getByLabel("Value", { exact: true }).fill("a lot");
  await page.keyboard.press("Enter");
  await expect(page.getByText(/^Write one price/)).toBeVisible();
  await check(page);
  await page.getByLabel("Value", { exact: true }).fill("35 EUR");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Price is saved. 2 texts have an older value.")).toBeVisible();
  const old = page.getByRole("region", { name: "Price is now 35 EUR" });
  await expect(old.getByText("€29.00")).toBeVisible();
  await expect(old.getByText("29 euros")).toBeVisible();
  await check(page);
  await old.getByRole("button", { name: "Replace in 2 texts" }).click();
  await expect(page.getByText("2 texts say 35 EUR now.")).toBeVisible();
  await expect(old).toBeHidden();
  await check(page);

  // Each of them has a new version that says where it comes from.
  await page.getByRole("link", { name: "Content", exact: true }).click();
  await page.getByRole("link", { name: "Email sequence" }).click();
  await expect(page.getByText("Corrected from the fact sheet").first()).toBeVisible();
  await expect(page.getByLabel("Body").nth(1)).toHaveValue("Hi {first_name}, it is 35 euros.");
  await page.getByRole("button", { name: "This is a field {first_name}" }).click();
  await expect(page.getByText("{first_name} is marked as right.")).toBeAttached();
  await page.getByRole("button", { name: "Approve version 3" }).click();
  await expect(page.getByText("Version 3 is approved")).toBeVisible();
  await check(page);

  // The launch check names the ad with the gap, and nobody goes live over it without a word.
  await page.getByRole("link", { name: "Launch check" }).click();
  const gap = page.getByRole("listitem").filter({ hasText: /^Ads, variant 1, headline: \[City\]/ });
  await expect(gap).toBeVisible();
  await expect(page.getByText("{first_name}")).toBeHidden();
  await check(page);
  await page.getByRole("button", { name: "Go live" }).click();
  const reason = page.getByLabel(/^Why do you go live with \d+ open points\?$/);
  await expect(reason).toBeFocused();
  await check(page);
  await reason.fill("The ad tool puts the city in.");
  await page.getByRole("button", { name: "Go live" }).click();
  await expect(page.getByRole("heading", { name: "This campaign is active" })).toBeVisible();
  await page.reload();
  await expect(page.getByText("The ad tool puts the city in.")).toBeVisible();
  await expect(page.getByText("Active", { exact: true })).toBeVisible();
  await check(page);
  await gap.getByRole("link", { name: "Ads" }).click();
  await expect(page.getByRole("heading", { name: "Ads" })).toBeVisible();
});
