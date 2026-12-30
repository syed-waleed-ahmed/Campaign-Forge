import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  build: {
    // Inside the Python package, so that FastAPI finds it and a wheel can contain it.
    outDir: "../src/campaign_forge/web_dist",
    emptyOutDir: true,
    // The packages in the script ask for their notice wherever it goes.
    license: { fileName: "licenses.md" },
  },
  server: {
    // npm run dev uses the API of a running server: python -m campaign_forge.api
    proxy: { "/api": "http://127.0.0.1:8000" },
    // The fonts are shared with the Streamlit app.
    fs: { allow: ["..", "../app/static/fonts"] },
  },
  test: {
    environment: "jsdom",
    include: ["{src,preview}/**/*.test.{ts,tsx}"],
    setupFiles: "src/test-setup.ts",
    restoreMocks: true,
  },
});
