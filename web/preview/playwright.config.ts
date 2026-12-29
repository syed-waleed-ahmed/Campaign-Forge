import { defineConfig } from "@playwright/test";
import app from "../playwright.config";

/** The journey through the preview. It needs its build: run `npm run preview:build` first. */
export default defineConfig({
  ...app,
  testDir: ".",
  testMatch: "*.spec.ts",
  outputDir: "../test-results/preview",
});
