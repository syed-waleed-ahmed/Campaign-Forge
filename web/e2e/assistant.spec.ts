import { type Page, expect } from "@playwright/test";
import { openEmails, subjects } from "./emails";
import { check } from "./page";
import { test } from "./server";

const panel = (page: Page) => page.getByRole("region", { name: "Assistant", exact: true });
const tab = (page: Page, name: string) =>
  page.getByRole("navigation", { name: "Campaign" }).getByRole("link", { name });

test("the brief changes only after the user has seen old and new", async ({ page, server }) => {
  await openEmails(page);
  await tab(page, "Brief").click();
  await expect(page.getByLabel("Tone")).toHaveValue("Plain");
  await page.getByRole("button", { name: "Assistant" }).click();
  await expect(page.getByLabel("Your message")).toBeFocused();
  await check(page);

  server.hold();
  await page.keyboard.type("Change the tone to calm");
  await page.keyboard.press("Control+Enter");
  await expect(panel(page).getByText("Working...")).toBeVisible();
  await check(page);
  server.release();
  const change = panel(page).getByRole("region", { name: "Change the brief" });
  await expect(change.locator("del")).toHaveText("Plain");
  await expect(change.locator("ins")).toHaveText("calm");
  await expect(panel(page).getByText("Simulated", { exact: true })).toBeVisible();
  await check(page);
  await expect(page.getByLabel("Tone")).toHaveValue("Plain");

  await change.getByRole("button", { name: "Apply" }).click();
  await expect(change.getByText("Applied.")).toBeVisible();
  await expect(change).toBeFocused();
  await expect(page.getByLabel("Tone")).toHaveValue("calm");
  // The form goes on from the new brief.
  await page.getByLabel("Goal").fill("Orders and visits");
  await expect(page.getByText("All changes are saved.")).toBeVisible();
  await tab(page, "Content").click();
  await expect(page.getByText("Older brief").first()).toBeVisible();
  await check(page);

  // The conversation is still there after a reload, and gone after it is deleted.
  await page.reload();
  await page.getByRole("button", { name: "Assistant" }).click();
  await expect(change.getByText("Applied.")).toBeVisible();
  await panel(page).getByRole("button", { name: "Delete messages" }).click();
  await page.getByRole("button", { name: "Delete it" }).click();
  await expect(panel(page).getByText("For example:", { exact: true })).toBeVisible();
  await expect(change).toBeHidden();
});

test("the open text is changed from a phone, with the keyboard", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await openEmails(page);
  await subjects(page).first().fill("Typed and not saved");
  await page.getByRole("button", { name: "Assistant" }).focus();
  await page.keyboard.press("Enter");
  await page.keyboard.type("Make it shorter");
  await check(page);
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  const change = panel(page).getByRole("region", { name: /^Change Email sequence/ });
  await expect(change.getByText("1 model call")).toBeVisible();
  await check(page);

  // The page behind the panel keeps what was typed.
  await page.getByLabel("Your message").focus();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Assistant" })).toBeFocused();
  await expect(subjects(page).first()).toHaveValue("Typed and not saved");
  await page.keyboard.press("Enter");
  await change.getByRole("button", { name: "Dismiss" }).focus();
  await page.keyboard.press("Enter");
  await expect(change.getByText("Dismissed")).toBeVisible();
  await expect(change).toBeFocused();
  await page.keyboard.press("Escape");
  await page.reload();
  await page.getByRole("button", { name: "Assistant" }).click();
  await page.getByLabel("Your message").fill("Make it shorter");
  await panel(page).getByRole("button", { name: "Send" }).click();
  await change.last().getByRole("button", { name: "Apply" }).click();
  await expect(change.last().getByText("The run was started.")).toBeVisible();
  await change.last().getByRole("link", { name: "See the text" }).click();
  await expect(panel(page)).toBeHidden();
  await expect(page.getByRole("link", { name: "Version 2", exact: true })).toBeVisible();
  await expect(page.getByLabel("Body").nth(1)).toHaveValue(/^Simulated: /); // the longest one
});

test("an answer that was lost with the server can be asked for again", async ({ page, server }) => {
  await openEmails(page);
  await page.getByRole("button", { name: "Assistant" }).click();
  server.hold();
  await page.getByLabel("Your message").fill("What is still missing?");
  await panel(page).getByRole("button", { name: "Send" }).click();
  await expect(panel(page).getByText("Working...")).toBeVisible();

  await server.stop(); // in the middle of the answer
  server.release();
  await server.start();
  await expect(panel(page).getByText("The server stopped while it answered.")).toBeVisible({
    timeout: 20_000,
  });
  await check(page);
  await panel(page).getByRole("button", { name: "Ask again" }).click();
  await expect(panel(page).getByText("Simulated", { exact: true })).toBeVisible();
  await page.getByLabel("Your message").fill("And now?");
  await expect(panel(page).getByRole("button", { name: "Send" })).toBeEnabled();
});
