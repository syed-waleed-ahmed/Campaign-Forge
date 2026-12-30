import { copyFileSync } from "node:fs";
import { join } from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const root = import.meta.dirname;
const outDir = join(root, "dist");

/** The public preview: files for a static host, in the folder `dist` (ADR-068). */
export default defineConfig({
  root,
  // The path that the host serves the files under. GitHub Pages uses the name of the repository.
  base: process.env["PREVIEW_BASE"] ?? "/Campaign-Forge/",
  plugins: [
    react(),
    {
      // A static host answers an address that is no file with this page, and the app opens there.
      name: "deep-links",
      closeBundle: () => copyFileSync(join(outDir, "index.html"), join(outDir, "404.html")),
    },
  ],
  // Almost half of the script is the recording, and every page needs it.
  build: {
    outDir,
    emptyOutDir: true,
    license: { fileName: "licenses.md" },
    chunkSizeWarningLimit: 1000,
  },
});
