import { type Page, expect } from "@playwright/test";
import { check } from "../e2e/page";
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
  await expect(page.getByRole("heading", { name: "To check (1)" })).toBeVisible();

  // The recorded note goes with its words. New words are not checked, and the page says so.
  const gap = page.getByLabel("Description").last();
  await gap.fill("Comes apart into four pieces. We deliver to Italy. 32 EUR.");
  await expect(page.getByRole("heading", { name: "To check" })).toHaveCount(0);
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
    await expect(page.getByRole("banner")).toContainText("A recorded sample campaign");
    await expect(page.getByRole("banner").getByRole("link", { name: /^Install/ })).toHaveAttribute(
      "href",
      INSTALL,
    );
    // What the pages say when an answer is missing.
    await expect(main.getByRole("alert"), address).toHaveCount(0);
    // One of each kind of page is enough for the long check.
    const kind = address.replace(/\b(itm|run)-\w+|steps\/\w+|[?#].*/g, "");
    if (!kinds.has(kind)) await check(page, ["scrollable-region-focusable"]);
    kinds.add(kind);
    // That rule takes everything in a disabled fieldset for disabled. Only its controls are.
    for (const region of await main.locator("[role=region][tabindex='0']:visible").all()) {
      await region.focus();
      await expect(region).toBeFocused();
    }

    for (const link of await main.locator("..").locator("a[href]").all()) {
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

test("a page for reading has no controls, and says where they are", async ({
  page,
  site,
}) => {
  await page.goto(site);
  const campaign = await page.getByRole("link", { name: "Bottle launch" }).getAttribute("href");
  const base = (campaign ?? "").replace(/content$/, "").replace(PATH, site);
  for (const address of ["", "settings", ...["brief", "plan", "facts", "launch"].map((p) => base + p)]) {
    await page.goto(new URL(address, site).href);
    const main = page.getByRole("main");
    await expect(main.getByRole("link", { name: /^Install Campaign Forge to/ })).toBeVisible();
    await expect(main.getByRole("button")).toHaveCount(0);
    await expect(main.locator(":is(input, select, textarea):enabled")).toHaveCount(0);
    await expect(main.locator("a.button:visible")).toHaveCount(0);
  }
});
