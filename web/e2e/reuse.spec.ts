import { type Page, expect } from "@playwright/test";
import { check, signIn } from "./page";
import { test } from "./server";

/** A full campaign with all its texts, at its content. */
async function generated(page: Page) {
  await signIn(page);
  await page.goto("/campaigns/new/brief");
  await page.getByLabel("Campaign name").fill("Summer launch");
  await page.getByLabel("Type").selectOption({ label: "Full campaign" });
  for (const [label, text] of [
    ["Product name", "EcoSip bottle"],
    ["Product description", "A steel bottle that keeps water cold for 24 hours."],
    ["Audience", "Commuters who carry their own water"],
    ["Goal", "Orders in the first month"],
    ["Tone", "Plain and friendly"],
  ] as const) {
    await page.getByLabel(label, { exact: true }).fill(text);
  }
  await page.getByLabel("Instagram", { exact: true }).check();
  await page.getByLabel("Email", { exact: true }).check();
  await page.getByRole("button", { name: "Review the plan" }).click();
  await page.getByRole("button", { name: "Approve and generate (14 calls)" }).click();
  await expect(page.getByText("Last run completed")).toBeVisible();
}

const versionOf = (page: Page, title: string) =>
  page.getByRole("row", { name: new RegExp(`^${title}`) }).getByRole("cell").nth(2);

test("after a change of the channels only the texts that depend on them are written", async ({
  page,
  server,
}) => {
  await generated(page);
  await check(page);
  await page.getByRole("link", { name: "Plan", exact: true }).click();
  await expect(page.getByText("Nothing to write")).toBeVisible();
  await expect(page.getByRole("button", { name: /^Approve/ })).toBeHidden();
  await check(page);

  await page.getByRole("link", { name: "Brief" }).click();
  await page.getByLabel("Instagram", { exact: true }).uncheck();
  await page.getByLabel("LinkedIn", { exact: true }).check();
  await page.getByRole("button", { name: "Review the plan" }).click();
  await expect(page.getByText(/^6 of 14 if no text needs a second try/)).toBeVisible();
  await expect(page.getByRole("row", { name: /^Market research/ })).toContainText("Taken over");
  await expect(page.getByRole("row", { name: /^Social/ })).toContainText("Runs");
  await expect(page.locator(".outcome")).toContainText("KeepsCore copy and email sequence");
  await check(page);

  // The finished texts appear while the page stays open.
  server.hold();
  await page.getByRole("button", { name: "Approve and generate (6 calls)" }).click();
  await expect(page.getByText(/^Generating: 0 of \d+ steps/)).toBeVisible();
  await expect(page.getByText("5 steps were taken over from earlier runs.")).toBeVisible();
  await expect(versionOf(page, "Social calendar")).toHaveText("1 Generated");
  await check(page);
  server.release();
  await expect(versionOf(page, "Social calendar")).toHaveText("2 Generated");
  await expect(page.getByText("Last run completed")).toBeVisible();
  await expect(versionOf(page, "Email sequence")).toHaveText("1 Generated");
  await expect(page.getByText("6 model calls")).toBeVisible();
});

test("one text is written again, on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await generated(page);
  await page.getByRole("row", { name: /^Email sequence/ }).getByRole("link", { name: "Write again" }).click();
  const approve = page.getByRole("button", { name: "Approve and generate (1 call)" });
  await expect(approve).toBeVisible();
  await expect(page.getByLabel("What to write")).toHaveValue("only:email");
  await check(page);

  await page.getByLabel("What to write").selectOption("Everything again");
  await expect(page.getByRole("button", { name: "Approve and generate (14 calls)" })).toBeVisible();
  await page.getByLabel("What to write").selectOption("Email sequence again");
  await expect(approve).toBeVisible();
  await approve.click();
  await expect(page.getByText("Last run completed")).toBeVisible();
  // A phone has no column for the version: it is under the title.
  const row = (title: RegExp) => page.getByRole("row", { name: title });
  await expect(row(/^Email sequence/)).toContainText("Version 2, generated, just now");
  await expect(row(/^Core copy/)).toContainText("Version 1, generated");
});
