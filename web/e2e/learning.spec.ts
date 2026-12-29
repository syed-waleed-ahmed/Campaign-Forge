import { type Page, expect } from "@playwright/test";
import type { Campaign, Content } from "../src/api/client";
import { check, signIn } from "./page";
import { test } from "./server";

/**
 * What a person keeps of the texts is counted, and shown with enough of them only. A word that
 * a person keeps taking out is suggested as a banned word of the brand.
 */

/** A word that the offline demo writes in its emails. */
const WORD = "quick";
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
async function generated(
  page: Page,
  name: string,
  brand: string | null = null,
): Promise<Campaign> {
  const body = { name, workflow: "email-sequence", brief: BRIEF, brand_id: brand };
  const { id, revision } = await call<Campaign>(page, "POST", "/campaigns", body);
  await call(page, "POST", `/campaigns/${id}/generate`, { revision });
  let campaign: Campaign;
  do {
    campaign = await call<Campaign>(page, "GET", `/campaigns/${id}`);
  } while (campaign.run?.running);
  return campaign;
}

function pathOf(campaign: Campaign, title: string): string {
  const id = campaign.content.find((text) => text.title === title)?.id ?? title;
  return `/campaigns/${campaign.id}/content/${id}`;
}

async function approve(page: Page, campaign: Campaign, title: string, version = 1) {
  await call(page, "POST", `${pathOf(campaign, title)}/approval`, { version });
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

test("a word that a person keeps taking out is suggested, and banned if they say so", async ({
  page,
}) => {
  await signIn(page);
  const brand = { name: "EcoSip", voice: "Plain, warm and practical." };
  const { id } = await call<{ id: string }>(page, "POST", "/brands", brand);
  await page.goto(`/brands/${id}`);
  const words = page.getByRole("region", { name: "Suggested banned words" });
  await expect(words.getByText("you removed words from 0 of 4 texts")).toBeVisible();
  await check(page);

  let campaign: Campaign | undefined;
  for (let number = 1; number <= 4; number++) {
    campaign = await generated(page, `Campaign ${number}`, id);
    const path = pathOf(campaign, "Email sequence");
    const { data } = await call<Content>(page, "GET", path);
    const without = JSON.stringify(data).replaceAll(`${WORD} `, "");
    const edit = { base_version: 1, data: JSON.parse(without) as object };
    await call(page, "POST", `${path}/versions`, edit);
    await approve(page, campaign, "Email sequence", 2);
  }
  await page.reload();
  await expect(words.getByText("Removed from 4 of 4 texts in 4 campaigns")).toBeVisible();
  await expect(words.getByText(/The texts that its 4 campaigns have now are outdated/)).toBeVisible();
  await words.getByText("Show where").click();
  await expect(words.getByRole("link", { name: "Campaign 4: Email sequence" })).toBeVisible();
  await check(page);
  await page.setViewportSize({ width: 360, height: 740 });
  await check(page);

  // Not while the form has changes: the banned word would be a conflict with them.
  const ban = words.getByRole("button", { name: `Ban "${WORD}"` });
  await page.getByLabel("Voice", { exact: true }).fill("Loud.");
  await expect(ban).toBeDisabled();
  await page.getByRole("button", { name: "Save the brand" }).click();
  await expect(page.getByText("Saved.")).toBeVisible();
  await ban.focus();
  await page.keyboard.press("Enter");
  await expect(words.getByRole("status")).toHaveText(
    `"${WORD}" is a banned word of this brand now.`,
  );
  await expect(words.getByRole("heading")).toBeFocused();
  await expect(words.getByText("There is nothing to suggest now.")).toBeVisible();
  await expect(page.getByLabel("Banned words", { exact: true })).toHaveValue(WORD);
  await check(page);

  await page.goto(`/campaigns/${campaign?.id}/content`);
  await expect(page.getByRole("row", { name: /Email sequence/ })).toContainText("Older brand");
});
