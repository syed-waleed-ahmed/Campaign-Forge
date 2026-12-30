import { type Page, expect } from "@playwright/test";
import type { Campaign, CampaignList } from "../src/api/client";
import { HEADERS, check, json, signIn } from "./page";
import { type Server, test } from "./server";

/** What the fake Buffer and the fake Brevo of tests/fake_services.py have. */
interface Made {
  posts: { asked: Record<string, unknown> }[];
  emails: { asked: Record<string, unknown> }[];
}

const madeAt = (page: Page, { services }: Server) =>
  json<Made>(page.request.get(`http://127.0.0.1:${services}/made`));

/** The day on which the campaign starts, a week from now. */
const START = new Date(Date.now() + 7 * 86_400_000).toISOString().slice(0, 10);

test.use({ services: true, timezoneId: "Europe/Rome" });

test("approved posts and emails go to Buffer and Brevo, and nothing is sent by itself", async ({
  page,
  server,
}) => {
  await signIn(page);
  const url = `${server.url}/api/v2/campaigns`;
  const { campaigns } = await json<CampaignList>(page.request.get(url, { headers: HEADERS }));
  const id = campaigns[0]?.id ?? "";
  const { content, revision } = await json<Campaign>(
    page.request.get(`${url}/${id}`, { headers: HEADERS }),
  );
  const dates = { start: START, end: null };
  const dated = await page.request.patch(`${url}/${id}`, {
    headers: HEADERS,
    data: { revision, dates },
  });
  expect(dated.status()).toBe(200);
  const calendar = `/campaigns/${id}/calendar`;
  const textOf = (name: string) =>
    `/campaigns/${id}/content/${content.find((item) => item.name === name)?.id}`;

  // Nothing can go before a person has approved it, and the calendar leads to what is missing.
  await page.goto(calendar);
  const hint = page.getByText(/^Before you can send them to Buffer and Brevo, approve/);
  await expect(hint.getByRole("link")).toHaveCount(2);
  await expect(page.getByRole("button", { name: /^Send to/ })).toHaveCount(0);
  await check(page);
  for (const name of ["social", "email"]) {
    await page.goto(textOf(name));
    await page.getByRole("button", { name: "Approve version 1" }).click();
    await expect(page.getByText("Version 1 is approved")).toBeVisible();
  }
  expect(await madeAt(page, server)).toEqual({ posts: [], emails: [] });

  // A draft, with the keyboard.
  await page.goto(calendar);
  const first = page.getByRole("button", { name: "Send to Buffer (post 1)" });
  await first.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("combobox", { name: "Channel" })).toHaveValue("li");
  await expect(dialog.getByRole("radio", { name: "A draft" })).toBeChecked();
  await check(page);
  await dialog.getByRole("button", { name: "Send draft to Buffer" }).focus();
  await page.keyboard.press("Enter");
  const draft = page.getByRole("button", { name: "Draft in Buffer (post 1)" });
  await expect(draft).toBeVisible();
  await expect(draft).toBeFocused();

  // One for its day, at a time on the clock of the channel.
  await page.getByRole("button", { name: "Send to Buffer (post 2)" }).click();
  await dialog.getByRole("radio", { name: /^A post for/ }).check();
  await dialog.getByLabel("Time").fill("18:30");
  await check(page);
  await dialog.getByRole("button", { name: "Schedule in Buffer" }).click();
  await expect(page.getByRole("button", { name: "Scheduled in Buffer (post 2)" })).toBeVisible();
  const { posts } = await madeAt(page, server);
  expect(posts.map(({ asked }) => [asked["saveToDraft"] ?? false, asked["mode"]])).toEqual([
    [true, "addToQueue"],
    [false, "customScheduled"],
  ]);
  const day = new Date(Date.parse(START) + 3 * 86_400_000).toISOString().slice(0, 10);
  const due = new Date(String(posts[1]?.asked["dueAt"]));
  expect(due.toLocaleString("sv-SE", { timeZone: "Europe/Rome" })).toBe(`${day} 18:30:00`);

  // Buffer makes one, and the connection breaks before it can say so. Nothing goes there again.
  await page.request.post(`http://127.0.0.1:${server.services}/trouble`, { data: { cut: true } });
  await page.goto(`${textOf("social")}#posts.2`);
  await page.getByRole("button", { name: "Send to Buffer (post 3)" }).click();
  await dialog.getByRole("button", { name: "Send draft to Buffer" }).click();
  const unknown = page.getByRole("button", { name: "Unknown, look in Buffer (post 3)" });
  await expect(unknown).toBeVisible();
  await unknown.click();
  await expect(dialog.getByText("Nobody knows if this post arrived")).toBeVisible();
  await expect(dialog.getByRole("link", { name: /^Look in Buffer/ })).toBeVisible();
  await check(page);
  await page.keyboard.press("Escape");
  expect((await madeAt(page, server)).posts).toHaveLength(3);

  // An email is a draft in Brevo, on a phone.
  await page.setViewportSize({ width: 360, height: 740 });
  await page.goto(calendar);
  await page.getByRole("button", { name: "Send to Brevo (email 1)" }).click();
  await expect(dialog.getByText("Letter 1", { exact: true })).toBeVisible();
  await check(page);
  await dialog.getByRole("button", { name: "Send draft to Brevo" }).click();
  await expect(page.getByRole("button", { name: "Draft in Brevo (email 1)" })).toBeVisible();
  await check(page);
  const { emails } = await madeAt(page, server);
  expect(emails.map(({ asked }) => asked["subject"])).toEqual(["Letter 1"]);
  expect(emails[0]?.asked).not.toHaveProperty("scheduledAt");

  // The list of everything, and the history of the campaign.
  await page.goto("/deliveries");
  await expect(page.getByRole("row", { name: /post 3, version 1/ })).toContainText("Unknown");
  await expect(page.getByRole("row", { name: /email 1, version 1/ })).toContainText("Draft in Brevo");
  await check(page);
  await page.goto(`/campaigns/${id}/history`);
  await expect(page.getByText(/^Post 2 is scheduled in Buffer: /)).toBeVisible();
  await expect(page.getByText(/^Post 3 may have reached Buffer: /)).toBeVisible();
  await page.goto("/settings");
  await expect(page.getByRole("region", { name: "Buffer and Brevo" })).toContainText("Key is set");
  await check(page);
});
