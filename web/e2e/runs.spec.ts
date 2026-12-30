import { type Page, expect } from "@playwright/test";
import { check, signIn } from "./page";
import { KEY, test } from "./server";

const BRIEF = {
  product_name: "EcoSip bottle",
  product_description: "A steel bottle that keeps water cold for 24 hours. It costs 29 euros.",
  target_audience: "Commuters who carry their own water",
  goal: "Orders in the first month",
  tone: "Plain and friendly",
  channels: ["email"],
};

/** Calls the API as a program would, with the key of the user. */
async function call(page: Page, path: string, data: object): Promise<{ id: string }> {
  const answer = await page.request.post(path, { data, headers: { "X-API-Key": KEY } });
  expect(answer.ok(), await answer.text()).toBe(true);
  return (await answer.json()) as { id: string };
}

/** Starts a run that waits for a person after its third step. No campaign belongs to it. */
async function startGatedRun(page: Page) {
  await call(page, "/api/v1/workflows", {
    id: "gated",
    name: "Positioning first",
    inputs: { brief: "input.brief@1" },
    steps: [
      { id: "audience", agent: "audience_research", inputs: { brief: "input:brief" } },
      { id: "market", agent: "market_research", inputs: { brief: "input:brief" } },
      {
        id: "positioning",
        agent: "positioning",
        inputs: { brief: "input:brief", audience: "step:audience", market: "step:market" },
        approval: true,
      },
      {
        id: "strategy",
        agent: "marketing_strategist",
        inputs: {
          brief: "input:brief",
          positioning: "step:positioning",
          audience: "step:audience",
        },
      },
    ],
  });
  await call(page, "/api/v1/workflows/gated/run", { brief: BRIEF });
}

/** The id of a new campaign whose first run has just started. */
async function startCampaign(page: Page, workflow: string) {
  const created = await call(page, "/api/v2/campaigns", { name: "Summer", workflow, brief: BRIEF });
  await call(page, `/api/v2/campaigns/${created.id}/generate`, { revision: 1 });
  return created.id;
}

test("a run that waits is edited, approved and finishes", async ({ page }) => {
  await signIn(page);
  await page.goto("/runs");
  await expect(page.getByText("No runs yet")).toBeVisible();
  await check(page);
  await startGatedRun(page);
  await page.goto("/runs?status=waiting_for_approval");
  await page.getByRole("link", { name: "Positioning first" }).click();
  await expect(page.getByText(/waits for your approval/)).toBeVisible();
  await check(page);

  await page.getByRole("link", { name: "Read and decide" }).click();
  await expect(page.getByRole("article")).toBeVisible();
  await check(page);
  await page.getByRole("button", { name: "Edit" }).click();
  await check(page);
  const statement = page.getByLabel("Positioning statement");
  await statement.fill("");
  await page.getByRole("button", { name: "Approve with your changes" }).click();
  await expect(page.getByText("Nothing was approved, the run still waits")).toBeVisible();
  await expect(statement).toBeFocused();
  await check(page);

  // Leaving with a change asks first.
  await statement.fill("For people who refill, not rebuy.");
  await page.getByRole("link", { name: "Runs", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "Leave without saving?" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "Leave without saving?" })).toBeHidden();
  await expect(page.getByRole("link", { name: "Runs", exact: true })).toBeFocused();
  await page.getByLabel("Comment (optional)").fill("Shorter");
  await page.getByRole("button", { name: "Approve with your changes" }).click();

  await expect(page.getByText("Completed: 4 steps done")).toBeVisible();
  // The styles of the menu in the table of campaigns do not reach the second line of a step.
  await expect(page.locator("tr.more").first()).toHaveCSS("min-width", "0px");
  await check(page);
  await page.getByRole("link", { name: "Positioning", exact: true }).click();
  await expect(page.getByRole("article")).toContainText("For people who refill, not rebuy.");
  await expect(page.getByRole("button", { name: "Approve" })).toBeHidden();
  await check(page);
  await page.goBack();
  await page.getByRole("link", { name: "Audience research" }).click();
  await page.getByText(/^3 claims: 1 from a source/).click();
  await page.getByRole("link", { name: "Source 1" }).first().click();
  await page.getByText("What it says").first().click();
  await check(page);
});

test("a rejected result cancels the run", async ({ page }) => {
  await signIn(page);
  await startGatedRun(page);
  await page.goto("/runs?status=waiting_for_approval");
  await page.getByRole("link", { name: "Positioning first" }).click();
  await page.getByRole("link", { name: "Read and decide" }).click();
  await page.getByLabel("Comment (optional)").fill("Too vague");
  await page.getByRole("button", { name: "Reject" }).click();
  await check(page);
  await page.getByRole("button", { name: "Reject and cancel the run" }).click();
  await expect(page.getByText(/^Cancelled/)).toBeVisible();
  await check(page);
});

test("a run of a campaign is paused and goes on", async ({ page, server }) => {
  await signIn(page);
  server.hold();
  const id = await startCampaign(page, "email-sequence");
  await page.goto(`/campaigns/${id}/content`);
  await page.getByRole("link", { name: "Details of this run" }).click();
  await expect(page.getByText(/^Running/)).toBeVisible();
  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.getByText(/^Pausing/)).toBeVisible();
  await check(page);
  server.release();
  await expect(page.getByText(/^Paused/)).toBeVisible();
  await check(page);
  await page.getByRole("button", { name: "Resume" }).click();
  await expect(page.getByText(/^Completed/)).toBeVisible();
  await page.getByRole("link", { name: "Summer" }).click();
  await expect(page.getByText("Last run completed")).toBeVisible();
});

test("the strategy names its run and its sources", async ({ page }) => {
  await signIn(page);
  const id = await startCampaign(page, "full-campaign");
  await page.goto(`/campaigns/${id}/strategy`);
  await expect(page.getByRole("heading", { name: "Marketing plan" })).toBeVisible();
  await page.getByText(/^3 claims: 1 from a source/).first().click();
  await expect(page.getByText("From a source", { exact: true }).first()).toBeVisible();
  await check(page);
  await page.getByRole("link", { name: /^run of/ }).click();
  await expect(page.getByRole("table", { name: "Steps of the run" })).toBeVisible();
  await expect(page.getByText(/^Completed/)).toBeVisible();
  await check(page);
  await page.getByRole("link", { name: "Campaign report" }).click();
  await expect(page.getByRole("article")).toContainText("EcoSip bottle");
  await check(page);
  await page.goto("/runs");
  await expect(page.getByRole("link", { name: "Summer" })).toBeVisible();
  await check(page);
});

test("a run and the strategy name the run that a step was taken over from", async ({ page }) => {
  await signIn(page);
  const id = await startCampaign(page, "email-sequence");
  await page.goto(`/campaigns/${id}/content`);
  await expect(page.getByText("Last run completed")).toBeVisible();
  // The research does not depend on the tone.
  await page.goto(`/campaigns/${id}/brief`);
  await page.getByLabel("Tone").fill("Dry");
  await page.getByRole("link", { name: "Plan", exact: true }).click();
  await page.getByRole("button", { name: /^Approve/ }).click();
  await expect(page.getByText("Last run completed")).toBeVisible();

  await page.getByRole("link", { name: "Details of this run" }).click();
  await expect(page.getByText("Completed: 2 steps done, 2 taken over")).toBeVisible();
  const second = page.url();
  await check(page);
  await page.getByRole("link", { name: "Audience research" }).click();
  await expect(page.getByText(/^This run did not write it/)).toBeVisible();
  await check(page);
  await page.goto(`/campaigns/${id}/strategy`);
  await expect(page.getByText(/^Found out in the run of/)).toBeVisible();
  await check(page);
  await page.getByRole("link", { name: /^run of/ }).first().click();
  await expect(page.getByText("Completed: 4 steps done")).toBeVisible();
  expect(page.url()).not.toBe(second);
});

test("the main pages can be reached with the keyboard on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 });
  await signIn(page);
  const id = await startCampaign(page, "full-campaign");
  await startGatedRun(page);
  // They are in a menu here, which is closed as long as nobody asks for it.
  const pages = page.getByRole("navigation", { name: "Main", includeHidden: true });
  const open = async (name: string) => {
    const link = pages.getByRole("link", { name, includeHidden: true });
    await expect(link).toBeHidden();
    await page.getByRole("button", { name: "Menu" }).focus();
    await page.keyboard.press("Enter");
    await expect(link).toBeVisible();
    await check(page);
    for (let press = 0; press < 8; press++) {
      if (await link.evaluate((element) => element === document.activeElement)) break;
      await page.keyboard.press("Tab");
    }
    await expect(link).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page.getByRole("heading", { name, level: 1 })).toBeVisible();
    await expect(link).toHaveAttribute("aria-current", "page");
    await expect(link).toBeHidden();
    await expect(page.getByRole("main")).toBeFocused();
  };
  await open("Runs");
  await expect(page.getByRole("link", { name: "Positioning first" })).toBeVisible();
  await check(page);
  await open("Settings");
  await expect(page.getByRole("region", { name: "Keys" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Signed in" })).toBeVisible();
  await check(page);
  await open("Campaigns");

  await page.goto(`/campaigns/${id}/strategy`);
  await expect(
    pages.getByRole("link", { name: "Campaigns", includeHidden: true }),
  ).toHaveAttribute("aria-current", "true");
  const tabs = page.getByRole("navigation", { name: "Campaign", exact: true });
  for (const tab of await tabs.getByRole("link").all()) await expect(tab).toBeInViewport();
  await check(page);
  // The widest result: its tables scroll, not the page.
  await page.getByRole("link", { name: /^run of/ }).click();
  await page.getByRole("link", { name: "Campaign report" }).click();
  await expect(page.getByRole("article")).toBeVisible();
  await check(page);
  await page.goto("/runs?status=waiting_for_approval");
  await page.getByRole("link", { name: "Positioning first" }).click();
  await check(page);
  await page.getByRole("link", { name: "Read and decide" }).click();
  await page.getByRole("button", { name: "Edit" }).click();
  await check(page);
});

test("signing out everywhere ends the session of another browser", async ({ page, browser }) => {
  await signIn(page);
  const other = await browser.newContext({ baseURL: new URL(page.url()).origin });
  const second = await other.newPage();
  await signIn(second);
  await page.goto("/settings");
  await page.getByRole("button", { name: "Sign out everywhere" }).click();
  await check(page);
  await page.getByRole("dialog").getByRole("button", { name: "Sign out everywhere" }).click();
  await expect(page.getByLabel("API key")).toBeVisible();
  await second.reload();
  await expect(second.getByLabel("API key")).toBeVisible();
  await other.close();
});
