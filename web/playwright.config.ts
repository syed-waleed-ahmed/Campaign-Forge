import { defineConfig } from "@playwright/test";

/**
 * The tests start their own server (e2e/server.py) on the built app: run `npm run build`
 * first. CF_PYTHON is a Python with the "api" extra, CF_BROWSER an installed browser
 * ("chrome", "msedge") to use instead of Playwright's own Chromium.
 */
const channel = process.env["CF_BROWSER"];

export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  forbidOnly: !!process.env["CI"],
  // The longest one goes through the whole path with an accessibility check on every page.
  timeout: 150_000,
  reporter: "list",
  use: {
    ...(channel ? { channel } : {}),
    locale: "en-GB",
    // A colour that is changing would be measured halfway.
    contextOptions: { reducedMotion: "reduce" },
    trace: "retain-on-failure",
  },
});
