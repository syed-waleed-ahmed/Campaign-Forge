import { readFileSync } from "node:fs";
import { type Server, createServer } from "node:http";
import { extname, join } from "node:path";
import { test as base } from "@playwright/test";

const FOLDER = join(import.meta.dirname, "dist");
/** The path that the files are built for, as in vite.config.ts. */
export const PATH = process.env["PREVIEW_BASE"] ?? "/Campaign-Forge/";
const TYPES: Record<string, string> = {
  ".css": "text/css",
  ".html": "text/html",
  ".js": "text/javascript",
  ".json": "application/json",
  ".md": "text/markdown",
  ".woff2": "font/woff2",
};

/** A static host like GitHub Pages: an address that is no file gets 404.html and the status 404. */
function host(): Server {
  return createServer((request, response) => {
    const { pathname } = new URL(request.url ?? "/", "http://host");
    const send = (status: number, name: string) => {
      const body = readFileSync(join(FOLDER, name));
      const type = TYPES[extname(name)] ?? "application/octet-stream";
      response.writeHead(status, { "Content-Type": `${type}; charset=utf-8` }).end(body);
    };
    if (!pathname.startsWith(PATH)) {
      response.writeHead(404).end("Another site");
      return;
    }
    try {
      send(200, decodeURIComponent(pathname.slice(PATH.length)) || "index.html");
    } catch {
      send(404, "404.html");
    }
  });
}

/** `site` is the address of the preview, with its path. */
export const test = base.extend<{ site: string }>({
  // eslint-disable-next-line no-empty-pattern -- Playwright reads the names of the fixtures
  site: async ({}, provide) => {
    const server = host();
    await new Promise<void>((ready) => server.listen(0, "127.0.0.1", ready));
    const address = server.address();
    if (!address || typeof address === "string") throw new Error("no port");
    await provide(`http://127.0.0.1:${address.port}${PATH}`);
    server.closeAllConnections();
    server.close();
  },
});
