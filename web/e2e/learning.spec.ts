import { type Page, expect } from "@playwright/test";
import type { Campaign } from "../src/api/client";
import { check, signIn } from "./page";
import { test } from "./server";

/** What a person keeps of the texts is counted, and shown with enough of them only. */

const BRIEF = {
  product_name: "EcoSip bottle",
  product_description: "A steel bottle that keeps water cold for 24 hours. It costs 29 EUR.",
  target_audience: "Commuters who carry their own water",
  goal: "Orders in the first month",
  tone: "Plain and friendly",
  channels: ["email"],
};

async function call<T>(page: Page, method: string, path: string, data?: object): Promise<T> {
  const answer = await page.request.fetch(`/api/v2${path}`, {
    method,
    headers: { "X-CF-Client": "test" },
    ...(data ? { data } : {}),
  });
  expect(answer.ok(), `${method} ${path}: ${await answer.text()}`).toBe(true);
  return (await answer.json()) as T;
}

/** A campaign with its texts, as the offline demo writes them. */
async function generated(page: Page, name: string): Promise<Campaign> {
  const body = { name, workflow: "email-sequence", brief: BRIEF };
  const { id, revision } = await call<Campaign>(page, "POST", "/campaigns", body);
  await call(page, "POST", `/campaigns/${id}/generate`, { revision });
  let campaign: Campaign;
  do {
    campaign = await call<Campaign>(page, "GET", `/campaigns/${id}`);
  } while (campaign.run?.running);
  return campaign;
}

async function approve(page: Page, campaign: Campaign, title: string) {
  const id = campaign.content.find((text) => text.title === title)?.id ?? title;
  await call(page, "POST", `/campaigns/${campaign.id}/content/${id}/approval`, { version: 1 });
}

test("the page Runs says how much of the texts is kept, once there are enough", async ({ page }) => {
  await signIn(page);
  let campaign = await generated(page, "Campaign 1");
  await approve(page, campaign, "Core copy");
  await approve(page, campaign, "Email sequence");
  await page.getByRole("link", { name: "Runs" }).click();
  const report = page.getByRole("region", { name: "How much of the texts you keep" });
  const emails = report.getByRole("row", { name: /^Email marketing/ });
  await expect(emails.getByText("Not enough yet: 1 of 10 texts")).toBeVisible();
  await expect(report.getByText("%")).toHaveCount(0);
  await check(page);

  for (let number = 2; number <= 9; number++) {
    await approve(page, await generated(page, `Campaign ${number}`), "Email sequence");
  }
  // The tenth one is changed and approved by hand.
  campaign = await generated(page, "Campaign 10");
  await page.goto(`/campaigns/${campaign.id}/content`);
  await page.getByRole("link", { name: "Email sequence" }).click();
  await page.getByLabel("Body").first().fill("The bottle is here. It keeps your water cold.");
  await page.getByRole("button", { name: "Save as version 2" }).click();
  await page.getByRole("button", { name: "Approve version 2" }).click();
  await expect(page.getByText("Version 2 is approved")).toBeVisible();

  await page.getByRole("link", { name: "Runs" }).click();
  await expect(emails.getByText(/^9\d%/)).toBeVisible();
  await expect(emails.getByText(/^[\d,]+ of [\d,]+ words$/)).toBeVisible();
  await expect(emails.getByText("9 without a change", { exact: true })).toBeVisible();
  const writer = report.getByRole("row", { name: /^Copywriter/ });
  await expect(writer.getByText("Not enough yet: 1 of 10 texts")).toBeVisible();
  await expect(report.getByRole("row", { name: /^Email sequence/ })).toContainText("of 10 texts");
  await check(page);
  await page.setViewportSize({ width: 360, height: 740 });
  await check(page);
});
