import { type Page, expect } from "@playwright/test";
import { check, signIn } from "./page";
import { test } from "./server";

const BRIEF = {
  product_name: "EcoSip bottle",
  product_description: "A steel bottle that keeps water cold for 24 hours.",
  target_audience: "Commuters",
  goal: "Orders",
  tone: "Plain",
  channels: ["email"],
};

/** Prepares what a test does not look at. */
async function call<T>(page: Page, method: string, path: string, data?: unknown): Promise<T> {
  const answer = await page.request.fetch(`/api/v2${path}`, {
    method,
    headers: { "X-CF-Client": "test" },
    ...(data === undefined ? {} : { data }),
  });
  expect(answer.ok(), await answer.text()).toBe(true);
  return (await answer.json()) as T;
}

const create = (page: Page, name: string, more: object = {}) =>
  call<{ id: string }>(page, "POST", "/campaigns", {
    name,
    workflow: "email-sequence",
    brief: BRIEF,
    ...more,
  });

async function generate(page: Page, id: string) {
  await page.goto(`/campaigns/${id}/plan`);
  await page.getByRole("button", { name: /^Approve and generate/ }).click();
  await expect(page.getByText("Last run completed")).toBeVisible();
}

test("campaigns are found, copied, archived and deleted", async ({ page }) => {
  await signIn(page);
  const summer = await create(page, "Summer launch");
  await create(page, "Autumn mugs", { brief: { ...BRIEF, product_name: "Steel mug" } });
  await generate(page, summer.id);
  await page.goto("/");
  const row = (name: string) => page.getByRole("link", { name, exact: true });
  const act = async (name: string, action: string) => {
    await page.getByRole("button", { name: `Actions for ${name}`, exact: true }).click();
    await check(page);
    await page.getByRole("button", { name: action, exact: true }).click();
  };

  // The search is in the address: a reload and the back button keep it.
  await page.getByLabel("Search name or product").fill("mug");
  await expect(row("Summer launch")).toBeHidden();
  await expect(page).toHaveURL(/search=mug/);
  await page.reload();
  await expect(page.getByLabel("Search name or product")).toHaveValue("mug");
  await row("Autumn mugs").click();
  await expect(page.getByRole("heading", { name: "Autumn mugs" })).toBeVisible();
  await page.goBack();
  await expect(row("Autumn mugs")).toBeVisible();
  await expect(row("Summer launch")).toBeHidden();
  await page.getByLabel("Search name or product").fill("");
  await expect(row("Summer launch")).toBeVisible();

  await act("Summer launch", "Duplicate...");
  await page.getByLabel("Name of the copy").fill("Winter launch");
  await page.getByLabel(/^Take the newest/).check();
  await check(page);
  await page.getByRole("button", { name: "Duplicate", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Winter launch" })).toBeVisible();
  await page.getByRole("link", { name: "Content", exact: true }).click();
  await expect(page.getByRole("link", { name: "Email sequence" })).toBeVisible();
  await page.goto("/");

  await act("Autumn mugs", "Archive");
  await expect(row("Autumn mugs")).toBeHidden();
  await check(page);
  await page.goto("/?status=archived");
  await expect(row("Autumn mugs")).toBeVisible();
  await act("Autumn mugs", "Bring back");
  await expect(row("Autumn mugs")).toBeHidden();
  await page.goto("/");
  await expect(row("Autumn mugs")).toBeVisible();

  await act("Summer launch", "Delete...");
  const question = page.getByRole("dialog");
  await expect(question).toContainText("2 texts");
  await check(page);
  await question.getByRole("button", { name: "Keep it" }).click();
  await expect(row("Summer launch")).toBeVisible();
  await act("Summer launch", "Delete...");
  await question.getByRole("button", { name: "Delete for good" }).click();
  await expect(row("Summer launch")).toBeHidden();
  // The copy shares nothing with it.
  await row("Winter launch").click();
  await page.getByRole("link", { name: "Email sequence" }).click();
  await expect(page.getByRole("heading", { name: "Email 1" })).toBeVisible();
  await page.goto(`/campaigns/${summer.id}/content`);
  await expect(page.getByRole("heading", { name: "Campaign not found" })).toBeVisible();
});

test("a text of a campaign with a brand is checked against its rules", async ({ page }) => {
  await signIn(page);
  await page.goto("/brands");
  await expect(page.getByText("No brands yet")).toBeVisible();
  await check(page);
  await page.getByRole("link", { name: "New brand" }).click();
  await page.getByLabel("Name", { exact: true }).fill("EcoSip");
  await page.getByLabel("Voice", { exact: true }).fill("Plain, warm and practical.");
  await page.getByLabel("Never", { exact: true }).fill("Jokes about other brands");
  await page.getByLabel("Banned words").fill("cheap\nbest ever");
  await page.getByRole("button", { name: "Add a sentence" }).click();
  await page.getByLabel("Sentence 1", { exact: true }).fill("Hand wash only.");
  await page.getByLabel("Emails", { exact: true }).check();
  await check(page);
  await page.getByRole("button", { name: "Save the brand" }).click();
  await expect(page).toHaveURL(/\/brands\/ecosip$/);

  // The brand adds steps, and the plan says how many calls that makes.
  const { id } = await create(page, "Summer launch");
  await page.goto(`/campaigns/${id}/brief`);
  await page.getByLabel("Brand", { exact: true }).selectOption({ label: "EcoSip" });
  await expect(page.getByText("All changes are saved.")).toBeVisible();
  await page.getByRole("button", { name: "Review the plan" }).click();
  const approve = page.getByRole("button", { name: /^Approve and generate/ });
  await expect(approve).toBeVisible();
  const planned = /\d+/.exec(await approve.innerText())?.[0] ?? "none";
  await check(page);
  await approve.click();
  await expect(page.getByText("Last run completed")).toBeVisible();
  await expect(page.getByText(new RegExp(` ${planned} model calls,`))).toBeVisible();

  // A banned word in an edit is noted at its field, and listed with its place.
  await page.getByRole("link", { name: "Email sequence" }).click();
  await page.getByLabel("Body").first().fill("Not cheap, but it lasts. Hand wash only.");
  await page.getByRole("button", { name: "Save as version 2" }).click();
  await expect(page.getByRole("region", { name: "To check" })).toContainText("Email 1, body");
  await expect(page.getByText('EcoSip never uses "cheap".')).toBeVisible();
  await check(page);

  await page.getByRole("link", { name: "All texts" }).click();
  await expect(page.getByText("2 rules of EcoSip are not kept.")).toBeVisible();
  await page.getByRole("link", { name: "Brand check" }).click();
  await expect(page.getByRole("row", { name: /cheap/ })).toContainText("email 1, body");
  await expect(page.getByRole("row", { name: /Hand wash only/ })).toContainText("email 2");
  await page.getByRole("button", { name: /^Check/ }).click();
  await expect(page.getByRole("row", { name: /Jokes about/ })).toContainText("Not judged");
  // The styles of the list on the page Launch check do not reach this table.
  const guidelines = page.getByRole("table", { name: "Guidelines of the brand" });
  await expect(guidelines).toHaveCSS("list-style-type", "disc");
  await check(page);

  // Another brand profile marks the texts, a deleted one stops the next run.
  await page.goto("/brands/ecosip");
  await page.getByLabel("Voice", { exact: true }).fill("Loud.");
  await page.getByRole("button", { name: "Save the brand" }).click();
  await expect(page.getByText("Saved.")).toBeVisible();
  await page.goto("/");
  await expect(page.getByText(/2 texts were written for an older brief, brand or source/)).toBeVisible();
  await page.goto("/brands/ecosip");
  await page.getByRole("button", { name: "Delete..." }).click();
  await check(page);
  await page.getByRole("button", { name: "Delete for good" }).click();
  await expect(page.getByText("No brands yet")).toBeVisible();
  await page.goto(`/campaigns/${id}/plan`);
  await expect(page.getByText("The brand of this campaign was deleted")).toBeVisible();
  await check(page);
});

test("a saved audience fills a brief and changes it only when asked", async ({ page }) => {
  await signIn(page);
  const { id } = await create(page, "Summer launch");
  await page.goto(`/campaigns/${id}/brief`);
  await page.getByRole("link", { name: "Save this audience for other campaigns" }).click();
  await page.getByLabel("Name", { exact: true }).fill("Commuters");
  await page.getByLabel("Criteria").fill("25 to 45 years old");
  await page.getByRole("button", { name: "Add a persona" }).click();
  await page.getByLabel("Name of persona 1").fill("Mara");
  await page.getByLabel("About persona 1").fill("Two hours on the train every day.");
  await check(page);
  await page.getByRole("button", { name: "Save the audience" }).click();
  await expect(page).toHaveURL(/\/audiences\/aud-/);
  const audience = page.url();

  const text = page.getByLabel("Audience", { exact: true });
  await page.goto(`/campaigns/${id}/brief`);
  await page.getByLabel("Or use a saved one").selectOption({ label: "Commuters" });
  await check(page);
  await page.getByRole("button", { name: 'Use "Commuters"' }).click();
  await expect(text).toHaveValue(/Criteria: 25 to 45 years old\.\nMara: Two hours/);
  await expect(page.getByText("All changes are saved.")).toBeVisible();

  await page.goto(audience);
  await page.getByLabel("Description").fill("People who take the bus.");
  await page.getByRole("button", { name: "Save the audience" }).click();
  await expect(page.getByText("Saved.")).toBeVisible();
  await page.goto(`/campaigns/${id}/brief`);
  await expect(page.getByText(/It has changed since/)).toBeVisible();
  await expect(text).toHaveValue(/^Commuters\n/);
  await check(page);
  await page.getByRole("button", { name: "Use the new text" }).click();
  await page.getByRole("button", { name: 'Use "Commuters"' }).click();
  await expect(text).toHaveValue(/^People who take the bus\.\n/);
});

test("a name of one long word stays inside the window", async ({ page }) => {
  await signIn(page);
  const name = "Bottle".repeat(13);
  const { id: brand } = await call<{ id: string }>(page, "POST", "/brands", { name, voice: "Plain." });
  const { id } = await create(page, name.repeat(2).slice(0, 120), {
    brand_id: brand,
    brief: { ...BRIEF, product_name: name.repeat(2) },
  });
  await generate(page, id);
  for (const width of [1280, 360]) {
    await page.setViewportSize({ width, height: 740 });
    for (const path of ["/", "/brands", `/campaigns/${id}/brief`, `/campaigns/${id}/content`]) {
      await page.goto(path);
      await expect(page.getByText(name).first()).toBeVisible();
      await check(page);
    }
  }
});
