import AxeBuilder from "@axe-core/playwright";
import { type APIResponse, type Page, expect } from "@playwright/test";
import type { Campaign } from "../src/api/client";
import { KEY, type Server } from "./server";

export async function signIn(page: Page) {
  await page.goto("/");
  await page.getByLabel("API key").fill(KEY);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Campaigns", exact: true })).toBeVisible();
}

/**
 * WCAG 2.2 AA as far as a program can tell, and no page that is wider than its window. A rule in
 * `without` is left out, because it is wrong about this page.
 */
export async function check(page: Page, without: string[] = []) {
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme });
    const { violations } = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
      .disableRules(without)
      .analyze();
    expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join("\n")}`)).toEqual([]);
  }
  await fits(page);
}

/** The page is not wider than its window. */
export async function fits(page: Page) {
  const tooWide = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(tooWide, page.url()).toBeLessThanOrEqual(0);
}

export const HEADERS = { "X-API-Key": KEY };
export const json = async <T>(answer: Promise<APIResponse>) => (await (await answer).json()) as T;

/** A full campaign with its ads, posts and emails written by the offline demo. */
export async function generated(page: Page) {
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

/** The path of a generated text in a new campaign, made without the app. */
export async function generatedText(page: Page, server: Server): Promise<string> {
  const headers = HEADERS;
  const brief = {
    product_name: "EcoSip",
    product_description: "A steel bottle",
    target_audience: "Commuters",
    goal: "Orders",
    tone: "Plain",
    channels: ["email"],
  };
  const url = `${server.url}/api/v2/campaigns`;
  const data = { name: "Summer", workflow: "email-sequence", brief };
  const { id } = await json<Campaign>(page.request.post(url, { headers, data }));
  await page.request.post(`${url}/${id}/generate`, { headers, data: { revision: 1 } });
  let copy = "";
  await expect(async () => {
    const { content, run } = await json<Campaign>(page.request.get(`${url}/${id}`, { headers }));
    copy = content.find((item) => item.name === "copy")?.id ?? "";
    expect(copy !== "" && run?.running === false).toBe(true);
  }).toPass();
  return `/campaigns/${id}/content/${copy}`;
}
