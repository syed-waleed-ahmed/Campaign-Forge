import { type Page, expect } from "@playwright/test";
import { check, signIn } from "./page";
import { test } from "./server";

/** Generates a campaign of this type with the demo and opens one of its texts. */
async function openText(page: Page, workflow: string, title: string) {
  await signIn(page);
  const id = await page.evaluate(async (workflow) => {
    const send = async (path: string, body: object) => {
      const answer = await fetch(`/api/v2/campaigns${path}`, {
        method: "POST",
        headers: { "X-CF-Client": "web", "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      return (await answer.json()) as { id: string; revision: number };
    };
    const brief = {
      product_name: "EcoSip bottle",
      product_description: "A steel bottle that keeps water cold. It costs 29 euros.",
      target_audience: "Commuters",
      goal: "Orders",
      tone: "Plain",
      channels: ["instagram", "linkedin"],
    };
    const { id, revision } = await send("", { name: "Launch", workflow, brief });
    await send(`/${id}/generate`, { revision });
    return id;
  }, workflow);
  await page.goto(`/campaigns/${id}/content`);
  await expect(page.getByText("Last run completed")).toBeVisible();
  await page.getByRole("link", { name: title, exact: true }).click();
  await expect(page.getByText(/^Version 1\. /)).toBeVisible();
}

const group = (page: Page, name: string) => page.getByRole("group", { name, exact: true });
const saved = (page: Page, version: number) =>
  page.getByRole("link", { name: `Version ${version}`, exact: true });

test("an ad over the limit of its platform is corrected", async ({ page }) => {
  await openText(page, "ad-pack", "Ads");
  const ad = group(page, "Ad 1");
  await ad.getByLabel("Headline").fill("Cold water until the evening, every day");
  await expect(ad.getByText("39 of 40 recommended")).toBeVisible();
  await ad.getByLabel("Platform").selectOption("Google Search");
  await expect(ad.getByText("9 characters over the limit of 30")).toBeVisible();
  await expect(ad.getByRole("figure")).toContainText("Cold water until the evening, ...every day");
  await check(page);

  // It is not sent, and the field that needs the change has the focus.
  await page.keyboard.press("Control+s");
  await expect(ad.getByLabel("Headline")).toBeFocused();
  await expect(saved(page, 2)).toBeHidden();
  await page.keyboard.press("Control+a");
  await page.keyboard.type("Cold water until the evening");
  await expect(page.getByText(/needs a change/)).toBeHidden();
  await page.keyboard.press("Control+s");
  await expect(saved(page, 2)).toBeVisible();
  await expect(ad.getByLabel("Platform")).toHaveValue("Google Search");
  await check(page);
});

test("a social post is added with the keyboard and goes to its day", async ({ page }) => {
  await openText(page, "social-calendar", "Social calendar");
  const posts = page.getByRole("group", { name: /^Post \d+$/ });
  const before = await posts.count();
  await page.getByRole("button", { name: "Add a post" }).focus();
  await page.keyboard.press("Enter");
  const added = group(page, `Post ${before + 1}`);
  await expect(added.getByLabel("Platform")).toBeFocused();
  await check(page);
  await page.keyboard.press("Tab");
  await page.keyboard.press("Control+a");
  await page.keyboard.type("1");
  await added.getByLabel("Platform").selectOption("Facebook");
  await added.getByLabel("Format").fill("Photo");
  await added.getByLabel("Caption").fill("A post of my own");
  await added.getByLabel(/^Hashtags/).fill("ecosip, water");
  await added.getByLabel(/^Idea for the picture/).fill("A bottle on a desk");
  await added.getByLabel("Day").focus();
  await page.keyboard.press("Control+s");
  await expect(saved(page, 2)).toBeVisible();
  await expect(posts).toHaveCount(before + 1);

  // The server has sorted the posts, and the focus went along.
  const mine = await page.evaluate(() => {
    const post = document.activeElement?.closest("[role=group]");
    return [...(post?.querySelectorAll("textarea, input") ?? [])].map(
      (field) => (field as HTMLInputElement).value,
    );
  });
  expect(mine).toEqual(["1", "Photo", "A post of my own", "#ecosip #water", "A bottle on a desk"]);
  await check(page);

  // Out again, and back.
  await page.getByRole("button", { name: "Remove post 1", exact: true }).click();
  await expect(page.getByRole("button", { name: "Put it back" })).toBeFocused();
  await check(page);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("region", { name: "Unsaved changes" })).toBeHidden();
});

test("a risky claim is noted while it is typed, and nothing moves", async ({ page }) => {
  await openText(page, "ad-pack", "Core copy");
  const message = page.getByLabel("Primary message");
  await message.click();
  await page.keyboard.press("Control+a");
  const top = (field = message) => field.evaluate((element) => element.getBoundingClientRect().top);
  const before = await top();
  await page.keyboard.type("The best bottle for a commute.");
  await expect(page.getByRole("heading", { name: "To check (1)" })).toBeVisible();
  await expect(message).toHaveAccessibleDescription(/The best.*An absolute claim/);
  expect(await top()).toBe(before);
  await check(page);

  // Several notes need more room than the free line. The field below them stays in place.
  const body = page.getByLabel("Body copy");
  await message.fill("The best bottle, biodegradable and guaranteed.");
  await body.focus();
  const below = await top(body);
  await expect(page.getByRole("heading", { name: "To check (3)" })).toBeVisible();
  expect(Math.abs((await top(body)) - below)).toBeLessThan(1);

  // The list leads to the field.
  await page.getByLabel("Tagline").focus();
  await page.getByRole("button", { name: "Primary message" }).click();
  await expect(message).toBeFocused();
  await page.keyboard.press("Control+a");
  await page.keyboard.type("A good bottle for a commute.");
  await expect(page.getByRole("heading", { name: /^To check/ })).toBeHidden();
  await page.keyboard.press("Control+s");
  await expect(saved(page, 2)).toBeVisible();
});

test("every text of a full campaign has a form that fits a phone", async ({ page }) => {
  await openText(page, "full-campaign", "Core copy");
  const campaign = page.url().replace(/\/[^/]+$/, "");
  await page.goto(campaign);
  const texts = page.locator(".texts td:first-child a");
  await expect(texts.first()).toBeVisible(); // reading the names does not wait for them
  const names = await texts.allTextContents();
  expect(names.length).toBeGreaterThan(4);
  await page.setViewportSize({ width: 360, height: 740 });
  for (const name of names) {
    await page.goto(campaign);
    await page.getByRole("link", { name, exact: true }).click();
    await expect(page.getByText(/^Version 1\. /)).toBeVisible();
    await check(page);
  }
});
