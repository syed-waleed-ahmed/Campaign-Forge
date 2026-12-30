import { QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { beforeEach, expect, it, vi } from "vitest";
import type { Connectors } from "../api/connectors";
import { createQueryClient } from "../api/queries";
import type { Delivery, Webhook } from "../api/webhook";
import { SendToWebhook } from "../components/SendToWebhook";
import { Permissions } from "../lib/may";
import { TEXT, open, serve } from "../test-campaign";
import { DeliveriesPage } from "./Deliveries";

const WEBHOOK: Webhook = { host: "hooks.test", problem: null, on_approval: false };
const DELIVERY: Delivery = {
  id: "msg_1",
  campaign_id: "cmp-1",
  campaign_name: "Summer",
  content_id: "itm-1",
  title: "Email sequence",
  version: 2,
  status: "delivered",
  attempts: 1,
  http_status: 204,
  error: "",
  created_at: "2026-07-01T10:00:00Z",
  last_attempt_at: "2026-07-01T10:00:01Z",
  next_attempt_at: null,
  sent_by: null,
  destination: "webhook",
  part: null,
  target_name: "",
  mode: null,
  due_at: null,
  remote_id: null,
  remote_url: null,
};
const OFF = { connected: false, problem: null };
const ON = { connected: true, problem: null };
const FAILED: Delivery = {
  ...DELIVERY,
  id: "msg_2",
  status: "failed",
  error: "The receiver answered HTTP 404.",
};

let webhook: Webhook;
let connectors: Connectors;
let deliveries: Delivery[];
let refusal: string | null;
const sent: string[] = [];

beforeEach(() => {
  webhook = WEBHOOK;
  connectors = { buffer: OFF, brevo: OFF };
  deliveries = [];
  refusal = null;
  sent.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, options: RequestInit) => {
      const path = url.replace("/api/v2", "");
      let status = 200;
      let body: unknown = { items: deliveries, next_before: null };
      if (path === "/webhook") body = webhook;
      if (path === "/connectors") body = connectors;
      if (options.method === "POST") {
        sent.push(`${path} ${typeof options.body === "string" ? options.body : ""}`.trim());
        status = refusal ? 409 : 202;
        body = refusal
          ? { error: { type: "conflict", message: refusal, details: [] } }
          : { ...DELIVERY, status: "waiting", attempts: 0 };
      }
      return Promise.resolve(new Response(JSON.stringify(body), { status }));
    }),
  );
});

function show(element: React.ReactNode) {
  render(
    <QueryClientProvider client={createQueryClient()}>
      <MemoryRouter>{element}</MemoryRouter>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}
const panel = (approved: boolean) => (
  <SendToWebhook
    campaign="cmp-1"
    item="itm-1"
    version={2}
    approved={approved}
    outdated_by={[]}
    newest
  />
);

it("sends an approved version when the user asks for it", async () => {
  const user = show(panel(true));
  await screen.findByText("Approved texts go to hooks.test.");
  const button = await screen.findByRole("button", { name: "Send version 2" });
  // As the server has it during the attempt: due again later, in case this one gets lost.
  const later = "2099-07-01T10:02:00Z";
  deliveries = [{ ...DELIVERY, status: "waiting", http_status: null, next_attempt_at: later }];
  await user.click(button);
  await screen.findByText("Sending");
  expect(sent).toEqual(['/campaigns/cmp-1/content/itm-1/deliveries {"version":2}']);
  // It is on its way: there is nothing to press.
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.queryByText(/Next attempt/)).toBeNull();
});

it("says why a text waits, and when it is sent again", async () => {
  const error = "The receiver answered HTTP 503.";
  const later = "2099-07-01T10:02:00Z";
  deliveries = [{ ...DELIVERY, status: "waiting", error, next_attempt_at: later }];
  show(panel(true));
  await screen.findByText("Waiting");
  screen.getByText(error);
  screen.getByText(/^Next attempt: .*2099/);
});

it("says what is missing before a version can be sent", async () => {
  deliveries = [{ ...DELIVERY, version: 1 }]; // an older version was sent
  show(panel(false));
  await screen.findByText("Approve version 2 to send it.");
  expect(screen.queryByRole("button")).toBeNull();
  expect(screen.queryByText("Delivered")).toBeNull();
});

it("shows nothing on a server without a receiver", async () => {
  webhook = { host: null, problem: null, on_approval: false };
  show(
    <>
      {panel(true)}
      <DeliveriesPage />
    </>,
  );
  await screen.findByText(/This server sends nothing to other programs/);
  await screen.findByText("Nothing was sent yet.");
  expect(screen.queryByText(/go to/)).toBeNull();
});

it("lists what was sent, and sends it again", async () => {
  deliveries = [FAILED, DELIVERY];
  const user = show(<DeliveriesPage />);
  const failed = await screen.findByRole("row", { name: /Not delivered/ });
  const delivered = screen.getByRole("row", { name: / Delivered/ });
  within(failed).getByText("The receiver answered HTTP 404.");
  await user.click(within(failed).getByRole("button", { name: /^Send again/ }));
  expect(sent).toEqual(["/webhook/deliveries/msg_2/repeat"]);
  refusal = "Version 2 is not approved.";
  await user.click(within(delivered).getByRole("button", { name: /^Send again/ }));
  await screen.findByText("Version 2 is not approved.");
});

it("lists posts and emails with the place where they are", async () => {
  connectors = { buffer: ON, brevo: ON };
  const post: Delivery = {
    ...DELIVERY,
    id: "msg_3",
    title: "Social calendar",
    destination: "buffer",
    part: 3,
    target_name: "acme (LinkedIn)",
    mode: "scheduled",
    due_at: "2027-01-05T08:00:00Z",
  };
  const email: Delivery = {
    ...DELIVERY,
    id: "msg_4",
    destination: "brevo",
    part: 1,
    target_name: "news@acme.test",
    mode: "draft",
    status: "unknown",
    error: "We do not know if it arrived. Look in Brevo first.",
  };
  deliveries = [post, email];
  show(<DeliveriesPage />);
  await screen.findByText(
    "Approved texts go to hooks.test when you send them from their page. " +
      "You can send approved posts to Buffer and emails to Brevo from the calendar and from their text.",
  );
  const first = await screen.findByRole("row", { name: /Social calendar, post 3, version 2/ });
  within(first).getByText("Scheduled in Buffer");
  within(first).getByText(/^To be published .*2027/);
  within(first).getByText("acme (LinkedIn)");
  expect(within(first).getByRole("link").getAttribute("href")).toBe(
    "/campaigns/cmp-1/content/itm-1?version=2#posts.2",
  );
  const second = screen.getByRole("row", { name: /Email sequence, email 1, version 2/ });
  within(second).getByText("Unknown, look in Brevo");
  within(second).getByText(/Look in Brevo first/);
  const look = within(second).getByRole("link", { name: /^Look in Brevo/ });
  expect(look.getAttribute("href")).toBe("https://app.brevo.com");
  // A second one is made at the post or the email, where a person sees what is there.
  expect(screen.queryByRole("button")).toBeNull();
});

it("says who sent each, and who can send, to somebody who cannot", async () => {
  connectors = { buffer: ON, brevo: OFF };
  deliveries = [{ ...FAILED, sent_by: "Ada Kern" }];
  show(
    <Permissions value={["read", "edit"]}>
      <DeliveriesPage />
    </Permissions>,
  );
  await screen.findByText(
    "Approved texts go to hooks.test when an approver sends them from their page. " +
      "An approver can send approved posts to Buffer from the calendar and from their text.",
  );
  within(await screen.findByRole("row", { name: /Not delivered/ })).getByText("Ada Kern");
  expect(screen.queryByRole("button")).toBeNull();
});

it("says why nothing is sent although a webhook is set up", async () => {
  webhook = { host: null, problem: "CF_WEBHOOK_URL must start with https://.", on_approval: true };
  show(<DeliveriesPage />);
  await screen.findByText("CF_WEBHOOK_URL must start with https://.");
});

it("shows at once that an approval has sent the text", async () => {
  const text = "/campaigns/cmp-1/content/itm-1";
  const list = "GET /webhook/deliveries?campaign_id=cmp-1&content_id=itm-1";
  const approved = { ...TEXT, review: "approved", approved_at: "2026-07-02T10:00:00Z" };
  const server = serve({
    "GET /webhook": [200, { ...WEBHOOK, on_approval: true }],
    [list]: [200, { items: [], next_before: null }],
    [`POST ${text}/approval`]: [200, approved],
  });
  const user = open("content/itm-1");
  await screen.findByText("Approve version 2 to send it.");
  server.answers[list] = [200, { items: [DELIVERY], next_before: null }];
  server.answers[`GET ${text}?version=2`] = [200, approved];
  await user.click(screen.getByRole("button", { name: "Approve version 2" }));
  await screen.findByText("Delivered");
  screen.getByRole("button", { name: "Send version 2 again" });
});

it("does not send a text that was approved for an older brief or brand, and says why", async () => {
  const text = "/campaigns/cmp-1/content/itm-1";
  const approved = { ...TEXT, review: "approved", approved_at: "2026-07-02T10:00:00Z" };
  const server = serve({
    "GET /webhook": [200, WEBHOOK],
    "GET /webhook/deliveries?campaign_id=cmp-1&content_id=itm-1": [200, { items: [], next_before: null }],
    [`GET ${text}?version=2`]: [200, { ...approved, outdated: true, outdated_by: ["brief", "brand"] }],
    [`POST ${text}/approval`]: [200, approved],
  });
  const user = open("content/itm-1");
  await screen.findByText(/^Version 2 cannot be sent now. It was approved before the brief and the brand changed/);
  expect(screen.queryByRole("button", { name: "Send version 2" })).toBeNull();
  // One click, as the page says.
  server.answers[`GET ${text}?version=2`] = [200, approved];
  await user.click(screen.getByRole("button", { name: "Approve version 2" }));
  await screen.findByRole("button", { name: "Send version 2" });
  expect(screen.queryByText(/cannot be sent/)).toBeNull();
});

it("asks for no approval of an older version, which nobody can give", async () => {
  const older = { ...TEXT, version: { ...TEXT.version, number: 1 } };
  serve({
    "GET /webhook": [200, WEBHOOK],
    "GET /webhook/deliveries?campaign_id=cmp-1&content_id=itm-1": [200, { items: [], next_before: null }],
    "GET /campaigns/cmp-1/content/itm-1?version=1": [200, older],
  });
  open("content/itm-1?version=1");
  await screen.findByText("Version 1 cannot be sent: only the newest version can be approved.");
  expect(screen.queryByRole("button", { name: /^(Approve|Send) version/ })).toBeNull();
});
