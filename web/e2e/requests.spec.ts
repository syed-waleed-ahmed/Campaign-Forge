import { type Page, expect } from "@playwright/test";
import { openEmails, subjects } from "./emails";
import { check } from "./page";
import { test } from "./server";

const values = (page: Page) =>
  page.locator("main form :is(input, textarea)").evaluateAll((fields) =>
    fields.map((field) => (field as HTMLInputElement).value),
  );
const saved = (page: Page, version: number) =>
  page.getByRole("link", { name: `Version ${version}`, exact: true });

test("one email is changed on request, and the others stay as they are", async ({
  page,
  server,
}) => {
  await openEmails(page);
  const before = await values(page);
  await page.getByRole("button", { name: "Ask for a change" }).click();
  await expect(page.getByLabel("Part", { exact: true })).toBeFocused();
  await expect(page.getByText(/^1 model call\./)).toBeVisible();
  await check(page);
  await page.getByLabel("Part", { exact: true }).selectOption({ index: 3 });
  await expect(page.getByLabel("Part", { exact: true }).locator("option:checked")).toHaveText(/^Email 2: /);
  await page.getByLabel("What should be different?").fill("Shorter, mention the 2-year warranty");
  server.hold();
  await page.getByRole("button", { name: "Write a new version" }).click();
  await expect(page.getByText("Working on Email 2")).toBeVisible();
  await check(page);

  // It goes on without the page.
  await page.reload();
  await expect(page.getByText("Working on Email 2")).toBeVisible();
  server.release();
  await expect(saved(page, 2)).toBeVisible();
  await expect(page.getByText("Shorter, mention the 2-year warranty")).toBeVisible();
  await expect(page.getByText("Changed on request by the offline demo").first()).toBeVisible();
  await expect(subjects(page)).toHaveCount(3);
  const after = await values(page);
  const changed = after.flatMap((value, index) => (value === before[index] ? [] : [index]));
  expect(changed).toHaveLength(1);
  await expect(page.getByLabel("Body").nth(1)).toHaveValue(/^Simulated: /);
  await check(page);

  await page.getByRole("link", { name: "Compare version 1 with 2" }).click();
  await expect(page.getByRole("heading", { name: "Email 2, body" })).toBeVisible();
  await expect(page.locator(".changes > li")).toHaveCount(1);
});

test("a subject line is picked from options", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await openEmails(page);
  const first = await subjects(page).first().inputValue();
  await page.getByRole("button", { name: "Ask for a change" }).focus();
  await page.keyboard.press("Enter");
  await page.getByLabel("Part", { exact: true }).selectOption({ index: 2 });
  await page.getByLabel("Field", { exact: true }).selectOption({ label: "Subject line" });
  await page.getByRole("button", { name: "Show 3 options" }).click();
  const offer = page.getByRole("region", { name: "Options for email 1, subject line" });
  await expect(offer.getByRole("button", { name: /^Use option/ })).toHaveCount(3);
  await expect(offer).toContainText(first);
  await expect(saved(page, 2)).toBeHidden();
  await check(page);

  // Not while there is a change that is not saved.
  await subjects(page).nth(1).fill("Typed");
  await expect(offer.getByRole("button", { name: "Use option 2" })).toBeDisabled();
  await subjects(page).nth(1).press("Control+s");
  await expect(saved(page, 2)).toBeVisible();
  await offer.getByRole("button", { name: "Use option 2" }).click();
  await expect(saved(page, 3)).toBeVisible();
  await expect(offer).toBeHidden();
  await expect(subjects(page).first()).toHaveValue(/^Simulated 2: /);
  await expect(subjects(page).nth(1)).toHaveValue("Typed");
  await expect(page.getByRole("heading", { name: "Email sequence" })).toBeFocused();
});

test("a change does not replace an edit that was made meanwhile", async ({ page, server }) => {
  await openEmails(page);
  await page.getByRole("button", { name: "Ask for a change" }).click();
  await page.getByLabel("Part", { exact: true }).selectOption({ index: 3 });
  await page.getByLabel("What should be different?").fill("Shorter");
  server.hold();
  await page.getByRole("button", { name: "Write a new version" }).click();
  await expect(page.getByText("Working on Email 2")).toBeVisible();
  await subjects(page).first().fill("Typed while it was written");
  await page.keyboard.press("Control+s");
  await expect(saved(page, 2)).toBeVisible();
  server.release();
  const offer = page.getByRole("region", { name: "Not added yet: your change to email 2" });
  await expect(offer).toContainText("The edit was somewhere else, so adding the change keeps it.");
  await expect(saved(page, 3)).toBeHidden();
  await check(page);
  await offer.getByRole("button", { name: "Add it as version 3" }).click();
  await expect(saved(page, 3)).toBeVisible();
  await expect(subjects(page).first()).toHaveValue("Typed while it was written");
  await expect(page.getByLabel("Body").nth(1)).toHaveValue(/^Simulated: /);
});
