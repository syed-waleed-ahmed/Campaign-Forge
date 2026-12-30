import { type Locator, type Page, expect } from "@playwright/test";
import type { Campaign, CampaignList } from "../src/api/client";
import type { Delivery } from "../src/api/webhook";
import { HEADERS, check, json, signIn } from "./page";
import { type Server, test } from "./server";

/** The day so many days ago, in UTC. */
const day = (ago: number) => new Date(Date.now() - ago * 86_400_000).toISOString().slice(0, 10);
const morning = (ago: number) => `${day(ago)}T09:00:00.000Z`;

test.use({ services: true });

/** The campaign of the server. Its first three posts are drafts in Buffer, and its first email is
 * one in Brevo. */
async function sentCampaign(page: Page, server: Server): Promise<string> {
  const url = `${server.url}/api/v2/campaigns`;
  const { campaigns } = await json<CampaignList>(page.request.get(url, { headers: HEADERS }));
  const id = campaigns[0]?.id ?? "";
  const { content } = await json<Campaign>(page.request.get(`${url}/${id}`, { headers: HEADERS }));
  const send = async (name: string, part: number, service: string, to: object) => {
    const item = `${url}/${id}/content/${content.find((text) => text.name === name)?.id}`;
    if (part === 1) {
      await page.request.post(`${item}/approval`, { headers: HEADERS, data: { version: 1 } });
    }
    const data = { version: 1, ...to };
    const sent = await page.request.post(`${item}/parts/${part}/${service}`, {
      headers: HEADERS,
      data,
    });
    expect(sent.ok(), await sent.text()).toBe(true);
    // One after the other, so that the stand-in gives them their ids in this order.
    await expect(async () => {
      const all = await json<Delivery[]>(
        page.request.get(`${url}/${id}/deliveries`, { headers: HEADERS }),
      );
      expect(all.every(({ status }) => status === "delivered")).toBe(true);
    }).toPass();
  };
  for (const part of [1, 2, 3]) await send("social", part, "buffer", { channel_id: "li" });
  await send("email", 1, "brevo", { sender_id: 7 });
  return id;
}

/** What happens at Buffer and Brevo without this app. */
async function there(page: Page, { services }: Server, what: string, data: object) {
  const done = await page.request.post(`http://127.0.0.1:${services}/${what}`, { data });
  expect(done.ok()).toBe(true);
}

/** The page as it is, and on a phone. */
async function checkBoth(page: Page) {
  await check(page);
  const size = page.viewportSize();
  if (!size) return;
  await page.setViewportSize({ width: 360, height: 740 });
  await check(page);
  await page.setViewportSize(size);
}

const cells = (row: Locator) => row.getByRole("cell").allTextContents();

test("the totals of posts and emails come in from Buffer and Brevo after a look at them", async ({
  page,
  server,
}) => {
  await signIn(page);
  const id = await sentCampaign(page, server);
  await page.goto(`/campaigns/${id}/results`);
  const buffer = page.getByRole("region", { name: "Buffer", exact: true });
  const get = buffer.getByRole("button", { name: "Get results from Buffer" });

  // Three drafts have no numbers, and none of them becomes a 0.
  await get.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Check Buffer" })).toBeFocused();
  await expect(buffer.getByText("None of 3 posts has numbers.")).toBeVisible();
  await expect(buffer.getByText(/^Still a draft in Buffer: post 3 .*, post 2 .* and post 1/)).toBeVisible();
  await expect(buffer.getByRole("button", { name: /^Save/ })).toHaveCount(0);
  await buffer.getByRole("button", { name: "Close" }).click();
  await expect(get).toBeFocused();

  // A file has numbers of the same channel, with what it cost.
  await page.getByLabel("CSV file").setInputFiles({
    name: "ads.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(`Day,Channel,Impressions,Clicks,Spend\n${day(4)},LinkedIn,10000,100,50`),
  });
  await page.getByRole("button", { name: "Save 1 row" }).click();
  await expect(page.getByText("1 row of ads.csv saved.")).toBeVisible();

  // One post is out, one was deleted, and one is still a draft.
  const numbers = { impressions: 1500, clicks: 12 };
  await there(page, server, "post-is-out", { post_id: "post-1", at: morning(3), ...numbers });
  await there(page, server, "delete-post", { post_id: "post-2" });
  await get.click();
  await expect(buffer.getByText(/^1 of 3 posts has numbers\./)).toBeVisible();
  const first = buffer
    .getByRole("region", { name: "Posts in Buffer" })
    .getByRole("row", { name: /^Post 1, version 1/ });
  expect((await cells(first)).slice(-2)).toEqual(["1,500", "12"]);
  await expect(buffer.getByText("2 posts are left out")).toBeVisible();
  await expect(buffer.getByText(/^Not in Buffer any more: post 2/)).toBeVisible();
  await expect(buffer.getByText("LinkedIn: a file and Buffer both have numbers for it.")).toBeVisible();
  await expect(buffer.getByText(/^Spend and cost per click\. Buffer does not report/)).toBeVisible();
  await checkBoth(page);
  await buffer.getByRole("button", { name: "Save 1 row" }).click();
  await expect(page.getByText("1 row of Buffer saved.")).toBeVisible();
  await expect(page.getByText(/^The numbers of Buffer are totals since/)).toBeVisible();
  await expect(page.getByText("Some numbers may count twice")).toBeVisible();
  const channels = page.getByRole("region", { name: "Results by channel" });
  await expect(channels.getByRole("row", { name: /^LinkedIn/ })).toContainText("11,500");
  await checkBoth(page);

  // The file goes, and later the post has more: the newer total takes the place of the older one.
  await page.getByRole("button", { name: "Delete ads.csv" }).click();
  await page.getByRole("button", { name: "Delete the import" }).click();
  await expect(channels.getByRole("row", { name: /^LinkedIn/ })).toContainText("1,500");
  await expect(page.getByText("Some numbers may count twice")).toHaveCount(0);
  const more = { impressions: 2100, clicks: 30 };
  await there(page, server, "post-is-out", { post_id: "post-1", at: morning(3), ...more });
  await get.click();
  await expect(buffer.getByText("1 earlier row is replaced")).toBeVisible();
  await buffer.getByRole("button", { name: "Save 1 row" }).click();
  await expect(channels.getByRole("row", { name: /^LinkedIn/ })).toContainText("2,100");
  await get.click();
  await expect(buffer.getByText("These numbers are here already")).toBeVisible();
  await buffer.getByRole("button", { name: "Close" }).click();

  // An email has clicks. How often it was seen, Brevo does not say.
  const brevo = page.getByRole("region", { name: "Brevo", exact: true });
  await there(page, server, "email-is-out", { email_id: 11, at: morning(2), sent: 120, clickers: 9 });
  await brevo.getByRole("button", { name: "Get results from Brevo" }).click();
  const emails = brevo.getByRole("region", { name: "Emails in Brevo" });
  await expect(emails.getByRole("columnheader", { name: "Impressions" })).toHaveCount(0);
  await expect(brevo.getByText(/^Impressions and click rate\. Brevo does not report/)).toBeVisible();
  await checkBoth(page);
  await brevo.getByRole("button", { name: "Save 1 row" }).click();
  await expect(page.getByText(/from Brevo and Buffer\./)).toBeVisible();
  await expect(channels.getByRole("row", { name: /^Email/ })).toContainText("9");
  await expect(channels.getByRole("row", { name: /^Total/ })).toContainText("39");

  await page.goto("/settings");
  await expect(page.getByText("Buffer is set up")).toBeVisible();
  await expect(page.getByText("Brevo is set up")).toBeVisible();
  await check(page);
});
