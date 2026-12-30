import { type Browser, type Page, expect } from "@playwright/test";
import type { Campaign, CampaignList } from "../src/api/client";
import { HEADERS, check, fits, generatedText, json } from "./page";
import { type Server, test } from "./server";

const ADA = { name: "Ada Rossi", email: "ada@example.com", password: "four words of the owner" };
const BEA = { name: "Bea Klein", email: "bea@example.com", password: "other words for this one" };

/** Opens a link of a member and chooses the password. */
async function join(page: Page, link: string, who: typeof ADA) {
  await page.goto(link);
  await expect(page.getByLabel("Email")).toHaveValue(who.email);
  await page.getByLabel("New password", { exact: true }).fill(who.password);
  await page.getByRole("button", { name: "Save and sign in" }).click();
  await expect(page.getByRole("heading", { name: "Campaigns", exact: true })).toBeVisible();
}

/** Bea, invited by the owner on `page`, with a browser of her own. */
async function invited(page: Page, browser: Browser, server: Server, role: string) {
  await page.goto("/settings");
  await page.getByRole("button", { name: "Invite somebody" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Name").fill(BEA.name);
  await dialog.getByLabel("Email").fill(BEA.email);
  await dialog.getByRole("radio", { name: role }).check();
  await dialog.getByRole("button", { name: "Make the link" }).click();
  const link = await page.getByLabel(`Link for ${BEA.name}`).inputValue();
  const context = await browser.newContext({ baseURL: server.url, locale: "en-GB" });
  const bea = await context.newPage();
  await join(bea, link, BEA);
  return { bea, link };
}

async function setRole(page: Page, role: string) {
  await page.goto("/settings");
  await page.getByRole("button", { name: `Change ${BEA.name}` }).click();
  await page.getByRole("dialog").getByRole("radio", { name: role }).check();
  await page.getByRole("button", { name: "Save the role" }).click();
  await expect(page.getByText(`${BEA.name} has the role ${role} now.`)).toBeVisible();
}

test("an owner invites somebody, who signs in, and both work on one campaign", async ({
  page,
  browser,
  server,
}) => {
  const text = await generatedText(page, server);
  const link = await server.addOwner(ADA.name, ADA.email);

  // The invitation. Its secret does not stay in the address or in the history.
  await page.goto(link);
  await expect(page.getByText("You are invited as Ada Rossi")).toBeVisible();
  expect(page.url()).toBe(`${server.url}/join`);
  await check(page);
  await page.setViewportSize({ width: 360, height: 740 });
  await fits(page);
  await page.getByLabel("New password", { exact: true }).fill("too short");
  await page.getByRole("button", { name: "Save and sign in" }).click();
  await expect(page.getByText(/^Use at least 15 characters/)).toBeVisible();
  await expect(page.getByLabel("New password", { exact: true })).toBeFocused();
  await check(page);
  await page.setViewportSize({ width: 1280, height: 800 });
  await join(page, link, ADA);

  // The members, empty and with somebody in them.
  await page.goto("/settings");
  await expect(page.getByRole("cell", { name: "Owner" })).toBeVisible();
  await check(page);
  await page.getByRole("button", { name: "Invite somebody" }).click();
  await check(page);
  await page.keyboard.press("Escape");
  const { bea, link: used } = await invited(page, browser, server, "Editor");
  await check(page);
  await page.setViewportSize({ width: 360, height: 740 });
  await fits(page);
  await page.getByRole("button", { name: `Change ${BEA.name}` }).click();
  await check(page);
  await page.keyboard.press("Escape");
  await page.setViewportSize({ width: 1280, height: 800 });

  // An editor writes, and an approver decides.
  await bea.goto(text);
  await expect(bea.getByText("An approver has to approve this.")).toBeVisible();
  await expect(bea.getByRole("button", { name: /^Approve/ })).toHaveCount(0);
  await check(bea);
  await bea.getByLabel("Tagline").fill("Cold until the evening");
  await bea.keyboard.press("Control+s");
  await expect(bea.getByText("Saved as version 2.")).toBeAttached();
  await page.goto(text);
  await expect(page.getByText(/^Version 2\. Edited, by Bea Klein/)).toBeVisible();
  await page.getByRole("button", { name: "Approve version 2" }).click();
  await expect(page.getByText(/^By Ada Rossi/)).toBeVisible();
  const history = text.replace(/content\/.*/, "history");
  await bea.goto(history);
  const entry = (what: RegExp) => bea.getByRole("listitem").filter({ hasText: what });
  await expect(entry(/^.*Edited: /)).toContainText(BEA.name);
  await expect(entry(/^.*Approved: /)).toContainText(ADA.name);
  await check(bea);

  // Two people change the same brief. The second one reads who was first.
  const brief = text.replace(/content\/.*/, "brief");
  await bea.goto(brief);
  await page.goto(brief);
  await page.getByLabel("Goal", { exact: true }).fill("More orders");
  await expect(page.getByText("All changes are saved.")).toBeVisible();
  await bea.getByLabel("Goal", { exact: true }).fill("Newsletter sign-ups");
  await expect(bea.getByText(/was changed by Ada Rossi after you opened it/)).toBeVisible();
  await bea.getByRole("button", { name: "Use the saved one" }).click();
  await expect(bea.getByLabel("Goal", { exact: true })).toHaveValue("More orders");

  // The used link is worth nothing. A removed member is out, with what was typed still there.
  const stranger = await (await browser.newContext()).newPage();
  await stranger.goto(used);
  await expect(stranger.getByText("This link does not work")).toBeVisible();
  await check(stranger);
  await page.goto("/settings");
  await page.getByRole("button", { name: `Change ${BEA.name}` }).click();
  await page.getByRole("button", { name: "Remove..." }).click();
  await page.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(page.getByText(`${BEA.name} is removed.`)).toBeVisible();
  await bea.getByLabel("Goal", { exact: true }).fill("Typed too late");
  await expect(bea.getByText("Your session has ended")).toBeVisible();
  await expect(bea.getByLabel("Goal", { exact: true })).toHaveValue("Typed too late");
  await bea.goto("/login");
  await bea.getByLabel("Email").fill(BEA.email);
  await bea.getByLabel("Password").fill(BEA.password);
  await bea.keyboard.press("Enter");
  await expect(bea.getByText("The email address or the password is not right.")).toBeVisible();
  await check(bea);
  await page.goto(history);
  await expect(page.getByText(BEA.name).first()).toBeVisible();
});

test("a password is changed and signs in, and the old one does not", async ({
  page,
  browser,
  server,
}) => {
  await join(page, await server.addOwner(ADA.name, ADA.email), ADA);
  const other = await (await browser.newContext({ baseURL: server.url })).newPage();
  const signIn = async (password: string) => {
    await other.goto("/login");
    await other.getByLabel("Email").fill(ADA.email);
    await other.getByLabel("Password").fill(password);
    await other.getByRole("button", { name: "Sign in", exact: true }).first().click();
  };
  await signIn(ADA.password);
  await expect(other.getByRole("heading", { name: "Campaigns", exact: true })).toBeVisible();

  await page.goto("/settings");
  await page.getByLabel("Current password").fill(ADA.password);
  await page.getByLabel("New password", { exact: true }).fill("completely other words");
  await page.getByRole("button", { name: "Change the password" }).click();
  await expect(page.getByText(/^Your password is changed/)).toBeVisible();
  await check(page);

  // Every other browser is signed out, and only the new password works. It opens the page where
  // the browser was.
  await other.goto("/runs");
  await expect(other.getByRole("heading", { name: "Sign in" })).toBeVisible();
  await signIn(ADA.password);
  await expect(other.getByText("You are not signed in")).toBeVisible();
  await signIn("completely other words");
  await expect(other.getByRole("heading", { name: "Runs", exact: true })).toBeVisible();
  await page.goto("/runs");
  await expect(page.getByRole("heading", { name: "Runs", exact: true })).toBeVisible();
});

/** What somebody can use who only reads. Everything else would be refused by the server. */
const FOR_READERS =
  /^(Copy|Weeks|List|Launch check|Assistant|Close|Change the password|Sign out everywhere)\b/;

/** Opens each page, for somebody who only reads. Returns the requests that were refused. */
async function readsOnly(page: Page, paths: string[]): Promise<string[]> {
  const refused: string[] = [];
  page.on("response", (answer) => {
    if (answer.status() >= 400) refused.push(`${answer.status()} ${answer.url()}`);
  });
  for (const path of paths) {
    // Some controls depend on an answer that comes after the page is there.
    await page.goto(path, { waitUntil: "networkidle" });
    await expect(page.locator("main h1")).toBeVisible();
    await expect(page.locator("main .loading")).toHaveCount(0);
    for (const button of await page.locator("main button").all()) {
      expect((await button.innerText()).trim(), path).toMatch(FOR_READERS);
    }
    await check(page);
  }
  return refused;
}

test("a viewer sees every page and nothing that cannot be used", async ({
  page,
  browser,
  server,
}) => {
  const text = await generatedText(page, server);
  const [, id = ""] = /campaigns\/([^/]+)/.exec(text) ?? [];
  const headers = HEADERS;
  const url = `${server.url}/api/v2`;
  const send = async (method: string, path: string, data: object) => {
    const answer = await page.request.fetch(`${url}${path}`, { method, headers, data });
    expect(answer.ok(), await answer.text()).toBe(true);
    return (await answer.json()) as { id: string };
  };
  const brand = await send("POST", "/brands", { name: "EcoSip", voice: "Calm and exact." });
  const audience = await send("POST", "/audiences", {
    profile: {
      name: "On the way",
      description: "People who travel to work.",
      criteria: ["Travel three days a week"],
      personas: [{ name: "Kim", description: "Buys a coffee before the train." }],
    },
  });
  await send("POST", `/campaigns/${id}/sources`, { title: "Interview", text: "The old one leaks." });
  await send("POST", `/campaigns/${id}/facts`, { label: "Price", kind: "price", value: "29 euros" });
  await send("PUT", `/campaigns/${id}/landing-page`, { url: "https://ecosip.example/bottle" });
  await send("PUT", `/campaigns/${id}/results/targets/clicks`, { value: 100 });
  const imported = await page.request.post(`${url}/campaigns/${id}/results/imports?name=june.csv`, {
    headers: { ...headers, "Content-Type": "text/csv" },
    data: "Day,Channel,Clicks\n2026-06-01,Email,31\n",
  });
  expect(imported.ok()).toBe(true);
  const { run } = await json<Campaign>(page.request.get(`${url}/campaigns/${id}`, { headers }));

  await join(page, await server.addOwner(ADA.name, ADA.email), ADA);
  const { bea } = await invited(page, browser, server, "Viewer");
  await expect(bea.getByText("You can read everything here, but not change it.")).toBeVisible();
  const pages = ["brief", "plan", "facts", "strategy", "launch", "history", "content", "results"]
    .concat(["content/brand-check", "calendar"])
    .map((name) => `/campaigns/${id}/${name}`)
    .concat(["/", text, `/brands/${brand.id}`, `/audiences/${audience.id}`, "/brands"])
    .concat(["/audiences", "/runs", `/runs/${run?.id ?? ""}`, `/runs/${run?.id ?? ""}/steps/copy`])
    .concat(["/settings", "/deliveries", "/campaigns/new/brief", "/brands/new", "/audiences/new"]);
  const refused = await readsOnly(bea, pages);
  await bea.goto(`/campaigns/${id}/brief`);
  await expect(bea.getByText("EcoSip", { exact: true })).toBeVisible();
  await bea.getByText("Read it").click();
  await expect(bea.getByText("The old one leaks.")).toBeVisible();
  await bea.getByRole("button", { name: "Assistant" }).click();
  await expect(bea.getByText("Nobody has asked yet.")).toBeVisible();
  await expect(bea.getByLabel("Your message")).toHaveCount(0);
  await check(bea);
  expect(refused).toEqual([]);

  // Another role counts at once. The page learns it with its next load.
  await setRole(page, "Approver");
  await bea.goto(text);
  await bea.getByRole("button", { name: "Approve version 1" }).click();
  await expect(bea.getByText(/^By Bea Klein/)).toBeVisible();
  await bea.goto("/");
  await bea.getByRole("button", { name: "Actions for Summer" }).click();
  await expect(bea.getByText("Only an owner can delete a campaign.")).toBeVisible();
  await check(bea);

  // Less than the page still offers: the server refuses, and then the page knows it too.
  await bea.goto(text);
  await setRole(page, "Viewer");
  await bea.getByRole("button", { name: "Take the approval back" }).click();
  await expect(bea.getByText("You can read everything here, but not change it.")).toBeVisible();
  await expect(bea.getByRole("button", { name: "Take the approval back" })).toHaveCount(0);
});

test.describe("on a server with Buffer, Brevo and Google Analytics", () => {
  test.use({ services: true, visits: { all: [] } });

  test("everybody reads who has sent a post, and a viewer sends nothing", async ({
    page,
    browser,
    server,
  }) => {
    const url = `${server.url}/api/v2/campaigns`;
    const { campaigns } = await json<CampaignList>(page.request.get(url, { headers: HEADERS }));
    const id = campaigns[0]?.id ?? "";
    const { content } = await json<Campaign>(
      page.request.get(`${url}/${id}`, { headers: HEADERS }),
    );
    const calendar = `/campaigns/${id}/calendar`;
    const textOf = (name: string) =>
      `/campaigns/${id}/content/${content.find((item) => item.name === name)?.id ?? ""}`;
    await join(page, await server.addOwner(ADA.name, ADA.email), ADA);
    const { bea } = await invited(page, browser, server, "Approver");

    await bea.goto(textOf("social"));
    await bea.getByRole("button", { name: "Approve version 1" }).click();
    await bea.getByRole("button", { name: "Send to Buffer (post 1)" }).click();
    await bea.getByRole("dialog").getByRole("button", { name: "Send draft to Buffer" }).click();
    await expect(bea.getByRole("button", { name: "Draft in Buffer (post 1)" })).toBeVisible();

    await page.goto("/deliveries");
    await expect(page.getByRole("row", { name: /post 1, version 1/ })).toContainText(BEA.name);
    await check(page);
    await page.goto(`/campaigns/${id}/history`);
    const entry = page.getByRole("listitem").filter({ hasText: /Post 1 is .* in Buffer/ });
    await expect(entry).toContainText(BEA.name);
    // Before a second one is made, the other person is named.
    await page.goto(calendar);
    await page.getByRole("button", { name: "Draft in Buffer (post 1)" }).click();
    await expect(page.getByRole("dialog").getByText(/^Bea Klein sent it\./)).toBeVisible();
    await check(page);

    // The post of Bea is out, and Ada gets its numbers.
    const results = `/campaigns/${id}/results`;
    const out = { post_id: "post-1", at: new Date(Date.now() - 86_400_000).toISOString() };
    await page.request.post(`http://127.0.0.1:${server.services}/post-is-out`, {
      data: { ...out, impressions: 1500, clicks: 12 },
    });
    await page.goto(results);
    await page.getByRole("button", { name: "Get results from Buffer" }).click();
    await page.getByRole("button", { name: "Save 1 row" }).click();
    await expect(page.getByText("1 row of Buffer saved.")).toBeVisible();

    await setRole(page, "Viewer");
    const pages = [calendar, textOf("social"), textOf("email"), results];
    expect(await readsOnly(bea, [...pages, "/deliveries", "/settings"])).toEqual([]);
    await bea.goto(calendar);
    await expect(bea.getByText("Draft in Buffer")).toBeVisible();
    await bea.goto(textOf("social"));
    const panel = bea.getByRole("complementary", { name: "Buffer" });
    await expect(panel).toContainText("1 post of version 1 is there.");
    await expect(panel).toContainText("An approver can send the posts.");
    await bea.goto(results);
    await expect(bea.getByRole("region", { name: "Results by channel" })).toContainText("1,500");
    await expect(bea.getByRole("region", { name: /^(Buffer|Brevo|Google Analytics)$/ })).toHaveCount(0);
  });
});
