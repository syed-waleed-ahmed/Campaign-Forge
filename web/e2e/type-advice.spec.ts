import { type Page, expect } from "@playwright/test";
import { check, signIn } from "./page";
import { test } from "./server";

/** A suggested type of campaign: asked for, used or left alone, and never from the offline demo. */

const BRIEF = {
  "Product name": "EcoSip bottle",
  "Product description": "A steel bottle that keeps water cold for 24 hours. It costs 29 euros.",
  Audience: "Commuters who carry their own water",
  Goal: "Orders in the first month",
  Tone: "Plain and friendly",
};

async function write(page: Page) {
  await signIn(page);
  await page.getByRole("link", { name: "New campaign" }).click();
  for (const [label, text] of Object.entries(BRIEF)) {
    await page.getByLabel(label, { exact: true }).fill(text);
  }
}
const ask = (page: Page) => page.getByRole("button", { name: "Suggest a type" });
const type = (page: Page) => page.getByLabel("Type");

test("the offline demo offers no suggestion", async ({ page }) => {
  await write(page);
  await page.getByLabel("Email", { exact: true }).check();
  await expect(page.getByText("All changes are saved.")).toBeVisible();
  await expect(ask(page)).toHaveCount(0);
});

test.describe("with a model", () => {
  test.use({
    planner: {
      template: "product-launch",
      disabled_steps: ["email", "no-such-step"],
      rationale: "The brief is about first orders for one new product.",
    },
  });

  test("a type is suggested, and used only on request", async ({ page, server }) => {
    await write(page);
    await expect(ask(page)).toBeDisabled();
    await page.getByLabel("Email", { exact: true }).check();
    await expect(ask(page)).toBeEnabled();
    const before = await type(page).inputValue();

    server.hold();
    await ask(page).focus();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("button", { name: "Reading the brief..." })).toBeDisabled();
    await check(page);
    server.release();
    await expect(page.getByText("Suggested: Product launch")).toBeVisible();
    await expect(page.getByText("Without these steps: Email marketing.")).toBeVisible();
    await expect(type(page)).toHaveValue(before);
    await page.setViewportSize({ width: 360, height: 780 });
    await check(page);

    // It was said about this brief and no other one.
    await page.getByLabel("Goal").fill("Visits");
    await expect(page.getByText("Suggested: Product launch")).toHaveCount(0);
    await ask(page).click();
    await page.getByRole("button", { name: "Use this" }).click();
    await expect(type(page)).toHaveValue("product-launch");
    await expect(type(page)).toBeFocused();
    await expect(page.getByText("All changes are saved.")).toBeVisible();

    await page.getByRole("button", { name: "Review the plan" }).click();
    await expect(page.getByRole("checkbox", { name: /Email marketing/ })).not.toBeChecked();
  });

  test("a server that is gone is a reason, and the button is still there", async ({
    page,
    server,
  }) => {
    await write(page);
    await page.getByLabel("Email", { exact: true }).check();
    await expect(page.getByText("All changes are saved.")).toBeVisible();
    await server.stop();
    await ask(page).click();
    await expect(page.getByRole("alert")).toContainText("There is no suggestion");
    await server.start();
    await page.getByRole("button", { name: "Try again" }).click();
    await expect(page.getByText("Suggested: Product launch")).toBeVisible();
  });
});
