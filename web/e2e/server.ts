import { type ChildProcess, execFile, spawn } from "node:child_process";
import { existsSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { promisify } from "node:util";
import { test as base, expect } from "@playwright/test";

const SOURCE = resolve(import.meta.dirname, "../../src");
const PYTHON = process.env["CF_PYTHON"] ?? "python";
/** The same values as in server.py. */
export const KEY = "browser-test-key-0123456789";
export const WEBHOOK_KEY = "the secret of the browser tests!";

/** day, utm_campaign, utm_content, sessions, key events */
export type Visit = [string, string, string, number, number];

/** A server of its own for every test, which the test can stop and start again. */
export class Server {
  readonly url: string;
  private readonly folder = mkdtempSync(join(tmpdir(), "campaign-forge-web-"));
  private process: ChildProcess | undefined;

  constructor(
    private readonly port: number,
    private readonly webhook: string | null,
    /** The port of the Buffer and the Brevo of this test. 0: it has none. */
    readonly services = 0,
    private readonly visits: Visit[] | null = null,
    private readonly planner: object | null = null,
  ) {
    this.url = `http://127.0.0.1:${port}`;
  }

  async start(): Promise<void> {
    const settings = [this.port, this.folder, this.webhook ?? "", this.services].map(String);
    const child = spawn(
      PYTHON,
      [join(import.meta.dirname, "server.py"), ...settings],
      {
        stdio: "inherit",
        env: {
          ...process.env,
          PYTHONPATH: SOURCE,
          E2E_PLANNER: this.planner ? JSON.stringify(this.planner) : "",
          ...(this.visits && { E2E_VISITS: JSON.stringify(this.visits) }),
        },
      },
    );
    this.process = child;
    for (let attempt = 0; attempt < 300; attempt++) {
      if (child.exitCode !== null) throw new Error("The server did not start.");
      const answer = await fetch(`${this.url}/health`).catch(() => null);
      if (answer?.ok) return;
      await new Promise((done) => setTimeout(done, 100));
    }
    throw new Error("The server does not answer.");
  }

  /** Ends it at once, in the middle of whatever it does. */
  async stop(): Promise<void> {
    const child = this.process;
    this.process = undefined;
    if (!child || child.exitCode !== null) return;
    const ended = new Promise((done) => child.once("exit", done));
    child.kill("SIGKILL");
    await ended;
  }

  /** Makes the first owner of the data of `KEY` with the command line. Returns the link. */
  async addOwner(name: string, email: string): Promise<string> {
    const { stdout } = await promisify(execFile)(
      PYTHON,
      ["-m", "campaign_forge", "members", "add-owner", name, email]
        .concat(["--key", "1", "--address", this.url, "--json"]),
      {
        cwd: this.folder,
        env: { ...process.env, PYTHONPATH: SOURCE, CF_MEMORY_DB: "memory.db", CF_API_KEYS: KEY },
      },
    );
    return (JSON.parse(stdout) as { link: string }).link;
  }

  /** The demo gives no answer until `release`. */
  hold(): void {
    writeFileSync(join(this.folder, "hold"), "");
  }

  release(): void {
    const file = join(this.folder, "hold");
    if (existsSync(file)) rmSync(file);
  }

  remove(): void {
    rmSync(this.folder, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
  }
}

async function freePort(): Promise<number> {
  return new Promise((done, failed) => {
    const probe = createServer();
    probe.once("error", failed);
    probe.listen(0, "127.0.0.1", () => {
      const address = probe.address();
      probe.close(() => {
        if (address && typeof address === "object") done(address.port);
        else failed(new Error("no port"));
      });
    });
  });
}

interface Fixtures {
  server: Server;
  webhook: string | null;
  services: boolean;
  visits: { all: Visit[] } | null;
  planner: object | null;
  blocked: string[];
}

export const test = base.extend<Fixtures>({
  /** Where the server sends approved texts. */
  webhook: [null, { option: true }],
  /** Whether it has a Buffer and a Brevo, and a campaign for them. */
  services: [false, { option: true }],
  /** What the stand-in for Google Analytics has counted. Without it, no such service is set up. */
  visits: [null, { option: true }],
  /** What the planner answers. The demo then passes for a real provider. */
  planner: [null, { option: true }],
  /** What the Content-Security-Policy stopped. The app itself must never run into it. */
  blocked: [
    async ({ context }, provide) => {
      const blocked: string[] = [];
      context.on("console", (message) => {
        if (message.text().includes("Content Security Policy")) blocked.push(message.text());
      });
      await provide(blocked);
      expect(blocked).toEqual([]);
    },
    { auto: true },
  ],
  server: async ({ webhook, services, visits, planner }, provide) => {
    const port = services ? await freePort() : 0;
    const server = new Server(await freePort(), webhook, port, visits?.all, planner);
    try {
      await server.start();
      await provide(server);
    } finally {
      await server.stop();
      server.remove();
    }
  },
  baseURL: async ({ server }, provide) => provide(server.url),
});
