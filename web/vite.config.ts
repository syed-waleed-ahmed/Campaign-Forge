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
    // One script: about 680 kB, and 207 kB as the server sends it. The pages are not files
    // of their own, because a page that is open during an update would then ask for files
    // that the update removed. The build warns when the script grows past this.
    chunkSizeWarningLimit: 750,
  },
  server: {
    // npm run dev uses the API of a running server: python -m campaign_forge.api
    proxy: { "/api": "http://127.0.0.1:8000" },
  },
  test: {
    environment: "jsdom",
    include: ["{src,preview}/**/*.test.{ts,tsx}"],
    setupFiles: "src/test-setup.ts",
    restoreMocks: true,
  },
});
