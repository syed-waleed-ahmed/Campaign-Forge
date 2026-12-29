import { createHmac } from "node:crypto";
import { type IncomingHttpHeaders, createServer } from "node:http";
import type { AddressInfo } from "node:net";
import { expect } from "@playwright/test";
import { check, generatedText, signIn } from "./page";
import { WEBHOOK_KEY, test as base } from "./server";

/** Another program that takes texts: what it answers, and what it got. */
interface Receiver {
  url: string;
  status: number;
  messages: { headers: IncomingHttpHeaders; body: string }[];
}

const test = base.extend<{ receiver: Receiver }>({
  // eslint-disable-next-line no-empty-pattern -- Playwright reads the names of the fixtures
  receiver: async ({}, provide) => {
    const receiver: Receiver = { url: "", status: 204, messages: [] };
    const program = createServer((request, response) => {
      let body = "";
      request.setEncoding("utf8");
      request.on("data", (part: string) => (body += part));
      request.on("end", () => {
        receiver.messages.push({ headers: request.headers, body });
        response.writeHead(receiver.status).end();
      });
    });
    await new Promise<void>((done) => program.listen(0, "127.0.0.1", done));
    receiver.url = `http://127.0.0.1:${(program.address() as AddressInfo).port}/texts`;
    await provide(receiver);
    program.close();
  },
  webhook: async ({ receiver }, provide) => provide(receiver.url),
});

test("an approved text goes to another program, also when that has to be corrected first", async ({
  page,
  server,
  receiver,
}) => {
  await signIn(page);
  await page.goto(await generatedText(page, server));
  const panel = page.getByRole("complementary", { name: "Webhook" });
  await expect(panel.getByText("Approve version 1 to send it.")).toBeVisible();
  await expect(panel.getByRole("button")).toBeHidden();
  await page.getByRole("button", { name: "Approve version 1" }).click();
  await expect(panel.getByRole("button", { name: "Send version 1" })).toBeVisible();
  await check(page);
  expect(receiver.messages).toEqual([]); // an approval alone sends nothing here

  receiver.status = 404;
  await panel.getByRole("button", { name: "Send version 1" }).focus();
  await page.keyboard.press("Enter");
  await expect(panel.getByText("Not delivered", { exact: true })).toBeVisible();
  await expect(panel.getByText("The receiver answered HTTP 404.")).toBeVisible();
  receiver.status = 204;
  await panel.getByRole("button", { name: "Send version 1 again" }).click();
  await expect(panel.getByText("Delivered", { exact: true })).toBeVisible();
  await check(page);

  // The same message twice, so that a program can tell. The second time is signed again.
  const ids = receiver.messages.map(({ headers }) => headers["webhook-id"]);
  expect(ids).toEqual([ids[0], ids[0]]);
  for (const { headers, body } of receiver.messages) {
    const signed = `${String(headers["webhook-id"])}.${String(headers["webhook-timestamp"])}.${body}`;
    const signature = createHmac("sha256", WEBHOOK_KEY).update(signed).digest("base64");
    expect(headers["webhook-signature"]).toBe(`v1,${signature}`);
    expect(JSON.parse(body)).toMatchObject({ data: { version: 1, campaign_name: "Summer" } });
  }

  // The campaign remembers how it went, and the settings lead to the list of everything.
  await page.getByRole("link", { name: "History" }).click();
  await expect(page.getByText(/^Delivered to the webhook: .*, version 1$/)).toBeVisible();
  await expect(page.getByText(/^Not delivered to the webhook: .*, version 1$/)).toBeVisible();
  await check(page);
  await page.getByRole("link", { name: "Settings" }).click();
  await page.getByRole("link", { name: "Webhook and deliveries" }).click();
  const line = page.getByRole("row", { name: /version 1/ });
  await expect(line.getByText("Delivered", { exact: true })).toBeVisible();
  await check(page);
  await page.setViewportSize({ width: 360, height: 740 });
  await check(page);
});
