import { type Page, expect } from "@playwright/test";
import { signIn } from "./page";

export const subjects = (page: Page) => page.getByLabel("Subject line", { exact: true });

/** Generates an email campaign with the demo and opens its emails. */
export async function openEmails(page: Page) {
  await signIn(page);
  const id = await page.evaluate(async () => {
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
      channels: ["email"],
    };
    const { id, revision } = await send("", { name: "Launch", workflow: "email-sequence", brief });
    await send(`/${id}/generate`, { revision });
    return id;
  });
  await page.goto(`/campaigns/${id}/content`);
  await expect(page.getByText("Last run completed")).toBeVisible();
  await page.getByRole("link", { name: "Email sequence" }).click();
  await expect(subjects(page)).toHaveCount(3);
}
