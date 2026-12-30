import { type Page, expect } from "@playwright/test";
import { check, fits } from "../e2e/page";
import { PATH, test } from "./host";

const INSTALL = "https://github.com/syed-waleed-ahmed/Campaign-Forge#installation";

/** What the browser did that a page without a server must not do. */
function watch(page: Page, address: string): string[] {
  const seen: string[] = [];
  page.on("request", (request) => {
    const url = request.url();
    if (!url.startsWith(address) && !url.startsWith("data:")) seen.push(url);
  });
  page.on("pageerror", (error) => seen.push(error.message));
  page.on("console", (message) => {
    // The host answers a deep link with the page and the status 404.
    if (message.type() === "error" && !message.text().includes("404")) seen.push(message.text());
  });
  return seen;
}

test("a visitor changes a text, and a reload brings the recorded one back", async ({
  page,
  context,
  site,
}) => {
  const seen = watch(page, site);
  await page.goto(site);
  await page.getByRole("link", { name: "Bottle launch" }).click();
  await page.getByRole("link", { name: "Ads", exact: true }).click();
  await expect(page.getByRole("heading", { name: "To check (2)" })).toBeVisible();

  // A recorded note goes with its words. New words are not checked, and the page says so.
  const gap = page.getByLabel("Description").last();
  await gap.fill("The perfect bottle for the way to work. We deliver to Italy. 32 EUR.");
  await expect(page.getByRole("heading", { name: "To check (1)" })).toBeVisible();
  await expect(page.getByText("The preview does not check new words.")).toBeVisible();
  await page.getByRole("button", { name: "Save as version 5" }).click();
  await expect(page.getByText("Version 5 is not approved")).toBeVisible();
  await check(page);
  await page.getByRole("button", { name: "Approve version 5" }).click();
  await expect(page.getByText("Version 5 is approved")).toBeVisible();

  await page.getByRole("link", { name: "Compare version 4 with 5" }).click();
  await expect(page.locator(".changes del")).toHaveText(["[countries]. "]);
  await expect(page.locator(".changes ins")).toHaveText(["Italy. "]);
  await page.locator(".picker select").first().selectOption("1");
  await expect(page.getByText(/fields have changed/)).toBeVisible();
  await page.getByRole("link", { name: "Close" }).click();

  await page.getByRole("link", { name: "Version 1", exact: true }).click();
  await page.getByRole("button", { name: "Restore this version" }).click();
  await expect(page.getByText("Version 6 is not approved")).toBeVisible();
  await page.getByRole("link", { name: "Version 5", exact: true }).click();
  await expect(page.getByRole("article")).toContainText("We deliver to Italy.");
  await check(page);

  await page.getByRole("link", { name: "History" }).click();
  await expect(page.getByRole("main")).toContainText("Ads, version 6");
  const deep = page.url();
  await page.reload();
  expect(page.url()).toBe(deep);
  await expect(page.getByRole("heading", { name: "Bottle launch" })).toBeVisible();
  await expect(page.getByRole("main")).toContainText("Ads, version 4");
  await expect(page.getByRole("main")).not.toContainText("Ads, version 6");

  expect(seen).toEqual([]);
  expect(await context.cookies()).toEqual([]);
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0);
});

test("every page opens by its address, and none offers what needs a server", async ({
  page,
  site,
}) => {
  const seen = watch(page, site);
  await page.setViewportSize({ width: 360, height: 740 });
  const waiting = [site];
  const known = new Set(waiting);
  const kinds = new Set<string>();
  for (let address = waiting.shift(); address; address = waiting.shift()) {
    await page.goto(address);
    const main = page.getByRole("main");
    await expect(main.getByRole("heading", { level: 1 }).first()).toBeVisible();
    await expect(main.getByText(/^Loading /)).toHaveCount(0);
    const about = page.getByRole("region", { name: "About this page" });
    await expect(about).toContainText("A recorded sample campaign");
    await expect(about.getByRole("link", { name: /^Install/ })).toHaveAttribute("href", INSTALL);
    // What the pages say when an answer is missing.
    await expect(main.getByRole("alert"), address).toHaveCount(0);
    // What is folded away belongs to the page too.
    await page.evaluate(() => {
      for (const details of document.querySelectorAll("details")) details.open = true;
    });
    await fits(page);
    // One of each kind of page is enough for the long check.
    const kind = address.replace(/\b(itm|run)-\w+|steps\/\w+|[?#].*/g, "");
    if (!kinds.has(kind)) await check(page, ["scrollable-region-focusable"]);
    kinds.add(kind);
    // That rule takes everything in a disabled fieldset for disabled. Only its controls are.
    for (const region of await main.locator("[role=region][tabindex='0']:visible").all()) {
      await region.focus();
      await expect(region).toBeFocused();
    }

    for (const link of await main.locator("..").locator("a[href]:visible").all()) {
      const url = new URL((await link.getAttribute("href")) ?? "", address);
      url.hash = "";
      if (url.href.startsWith(INSTALL.split("#")[0] ?? "")) continue;
      expect(url.href.startsWith(site), `${url.href} on ${address}`).toBe(true);
      if ((await link.getAttribute("download")) !== null) {
        const file = await page.request.get(url.href);
        expect(file.status(), url.href).toBe(200);
      } else if (!known.has(url.href)) {
        known.add(url.href);
        waiting.push(url.href);
      }
    }
  }
  expect(seen).toEqual([]);
  // The crawl found the pages, and not only the first one.
  expect(kinds.size).toBeGreaterThan(12);
});

test("what needs a model or another program is not offered, and a sentence says so", async ({
  page,
  site,
}) => {
  await page.goto(site);
  const main = page.getByRole("main");
  // There is one campaign: no search, no order and no menu.
  await expect(main.getByRole("search")).toHaveCount(0);
  await expect(main.getByRole("columnheader")).toHaveText([
    "Name",
    "Status",
    "Texts",
    "Started",
    "Last change",
  ]);
  await page.getByRole("link", { name: "Bottle launch" }).click();
  await expect(main.getByRole("link", { name: /to ask its assistant/ })).toBeVisible();
  await expect(main.getByRole("button", { name: "Assistant" })).toHaveCount(0);
  await expect(main.getByRole("link", { name: "Write again" })).toHaveCount(0);

  // The brand check is a recorded answer. Only a model can judge the rest of it.
  await expect(main).toContainText("1 rule of EcoSip is not kept.");
  await main.getByRole("link", { name: "Brand check" }).click();
  await expect(main.getByRole("row", { name: /Banned perfect/ })).toContainText("Found");
  await expect(main.getByText("Not judged")).toHaveCount(4);
  await expect(main.getByRole("button")).toHaveCount(0);

  await main.getByRole("link", { name: "Content", exact: true }).click();
  await main.getByRole("link", { name: "Core copy" }).click();
  await expect(main.getByText("Version 2 is approved")).toBeVisible();
  await expect(main.getByRole("link", { name: /to ask a model for a change/ })).toBeVisible();
  await expect(main.getByRole("button", { name: "Ask for a change" })).toHaveCount(0);
  await expect(main.getByRole("heading", { name: "Webhook" })).toHaveCount(0);
  await expect(main.getByRole("button", { name: /^Send/ })).toHaveCount(0);

  // A plan with something to write, and nothing to approve.
  await main.getByRole("link", { name: "Plan", exact: true }).click();
  await expect(main.getByRole("table", { name: "Steps of the plan" })).toBeVisible();
  await expect(main.getByText("Runs", { exact: true }).first()).toBeVisible();
  await expect(main.getByRole("heading", { name: "Approve" })).toHaveCount(0);
});

test("what one campaign cannot say yet is left out", async ({ page, site }) => {
  const main = page.getByRole("main");
  await page.goto(`${site}runs`);
  await expect(main.getByRole("table")).toBeVisible();
  await expect(main.getByRole("heading", { name: "How much of the texts you keep" })).toHaveCount(0);
  await page.goto(`${site}brands`);
  await main.getByRole("link", { name: "EcoSip" }).click();
  await expect(main.getByRole("textbox", { name: "Banned words" })).toHaveValue(/perfect/);
  await expect(main.getByRole("heading", { name: "Suggested banned words" })).toHaveCount(0);
  await expect(main.getByText(/not enough yet/i).filter({ visible: true })).toHaveCount(0);
});

test("a page whose script is gone says what to do", async ({ page, site }) => {
  await page.route("**/*.js", (route) => route.abort());
  await page.goto(site);
  await expect(page.getByRole("heading", { name: "The preview has not started" })).toBeVisible({
    timeout: 10_000,
  });
});

test("a page for reading has no controls, and says where they are", async ({
  page,
  site,
}) => {
  await page.goto(site);
  const campaign = await page.getByRole("link", { name: "Bottle launch" }).getAttribute("href");
  const base = (campaign ?? "").replace(/content$/, "").replace(PATH, site);
  const own = ["brief", "plan", "facts", "launch", "content/brand-check", "results"];
  const main = page.getByRole("main");
  for (const address of [
    "",
    "settings",
    "deliveries",
    "brands",
    "brands/ecosip",
    "brands/new",
    "audiences",
    "audiences/new",
    ...own.map((name) => base + name),
  ]) {
    await page.goto(new URL(address, site).href);
    await expect(main.getByRole("link", { name: /^Install Campaign Forge to/ })).toBeVisible();
    await expect(main.getByRole("button")).toHaveCount(0);
    await expect(main.locator(":is(input, select, textarea):enabled")).toHaveCount(0);
    // A link to a page stays, also when it looks like a button.
    await expect(main.locator("a.button:not(.back, [href$='/launch']):visible")).toHaveCount(0);
  }
});
