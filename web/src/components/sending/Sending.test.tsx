import { screen, waitFor, within } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";
import { beforeEach, expect, it } from "vitest";
import type { Channel, EmailOffer, PostOffer } from "../../api/connectors";
import type { Campaign, Content } from "../../api/client";
import type { Delivery } from "../../api/webhook";
import { type Answers, openPage, refusal } from "../../pages/open-page";
import { SESSION, VERSION, campaignWith, contentOf } from "../../test-content";

const ON = { connected: true, problem: null };
const OFF = { connected: false, problem: null };
const APPROVED = { review: "approved", approved_at: "2026-07-01T10:00:00Z" } as const;
const POSTS = contentOf("content.social@1", { title: "Social calendar", ...APPROVED });
const EMAILS = contentOf("content.email_sequence@1", { title: "Email sequence", ...APPROVED });
const ITEM = "/campaigns/cmp-1/content/itm-1";
const SENT = "GET /campaigns/cmp-1/deliveries";
const POST = `${ITEM}/parts/2/buffer`;
const EMAIL = `${ITEM}/parts/1/brevo`;

const DELIVERY: Delivery = {
  id: "msg_1",
  campaign_id: "cmp-1",
  campaign_name: "Summer",
  content_id: "itm-1",
  title: "Social calendar",
  version: 1,
  status: "delivered",
  attempts: 1,
  http_status: 200,
  error: "",
  created_at: "2026-07-01T10:00:00Z",
  sent_by: null,
  last_attempt_at: "2026-07-01T10:00:01Z",
  next_attempt_at: null,
  destination: "buffer",
  part: 2,
  target_name: "Acme (LinkedIn)",
  mode: "draft",
  due_at: null,
  remote_id: "post-1",
  remote_url: null,
};
const CHANNEL: Channel = {
  id: "ch-1",
  name: "Acme",
  network: "LinkedIn",
  timezone: "Europe/Rome",
  fits: true,
  problem: null,
  length: 40,
  limit: 3000,
  only_draft: [],
  notes: [],
  there: null,
  failure: "",
};
const PHOTOS: Channel = {
  ...CHANNEL,
  id: "ch-2",
  name: "Acme photos",
  network: "Instagram",
  fits: false,
  only_draft: ["Instagram takes no post without a picture."],
  notes: ["The picture is still missing."],
};
const OFFER: PostOffer = {
  platform: "LinkedIn",
  text: "Day 4: the bottle.\n\n#launch",
  link: "https://example.com/?utm_content=social-2-v1",
  picture: "A bottle on a desk",
  date: "2099-01-05",
  channels: [CHANNEL, PHOTOS],
};
const MAIL: EmailOffer = {
  subject: "Welcome",
  preview_text: "A bottle for you",
  html: "<p>Hello <strong>there</strong></p>",
  link: "",
  date: null,
  notes: [],
  senders: [
    { id: 7, name: "Acme", email: "news@acme.test" },
    { id: 9, name: null, email: "shop@acme.test" },
  ],
  there: null,
  failure: "",
};

let answers: Answers;

function answersFor(content: Content, campaign: Campaign = campaignWith(content)): Answers {
  return {
    "GET /campaigns/cmp-1": [200, campaign],
    [`GET ${ITEM}?version=1`]: [200, content],
    [`GET ${ITEM}/versions`]: [200, [VERSION]],
    "GET /connectors": [200, { buffer: ON, brevo: ON }],
    [SENT]: [200, []],
    [`GET ${POST}?version=1`]: [200, OFFER],
    [`GET ${EMAIL}?version=1`]: [200, MAIL],
  };
}

beforeEach(() => {
  answers = answersFor(POSTS);
});

const openText = () => openPage(ITEM, answers);
/** The dialog of the second post, or of the first email. */
async function dialogOf(user: UserEvent, name = "Send to Buffer (post 2)"): Promise<HTMLElement> {
  await user.click(await screen.findByRole("button", { name }));
  return screen.getByRole("dialog");
}

it("sends a post as a draft unless the person asks for more", async () => {
  const { user, sent, answers: server } = openText();
  const dialog = await dialogOf(user);
  within(dialog).getByRole("heading", { name: "Send post 2 to Buffer" });
  const channel = await within(dialog).findByRole<HTMLSelectElement>("combobox", { name: "Channel" });
  expect(channel.value).toBe("ch-1");
  // Exactly the text that goes there, and what is not in it.
  within(dialog).getByText(/Day 4: the bottle\.\s+#launch/);
  within(dialog).getByText("40 of 3,000 characters on LinkedIn");
  within(dialog).getByText(/^Without a picture\. .*A bottle on a desk$/);
  server[`POST ${POST}`] = [202, { ...DELIVERY, status: "waiting", attempts: 0 }];
  server[SENT] = [200, [DELIVERY]];
  await user.click(within(dialog).getByRole("button", { name: "Send draft to Buffer" }));
  await screen.findByRole("button", { name: "Draft in Buffer (post 2)" });
  expect(sent).toEqual([[`POST ${POST}`, { version: 1, channel_id: "ch-1" }]]);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect((await screen.findByText("post 2: Draft in Buffer")).getAttribute("role")).toBe("status");
});

it("schedules a post for its day on the clock of the channel", async () => {
  const { user, sent, answers: server } = openText();
  server[`POST ${POST}`] = [202, { ...DELIVERY, status: "waiting" }];
  const dialog = await dialogOf(user);
  await user.click(await within(dialog).findByRole("radio", { name: /^A post for .*5.*2099/ }));
  const time = within(dialog).getByLabelText<HTMLInputElement>("Time");
  expect(time.value).toBe("09:00");
  within(dialog).getByText(/In the time zone of the channel, Europe\/Rome/);
  await user.clear(time);
  await user.click(within(dialog).getByRole("button", { name: "Schedule in Buffer" }));
  within(dialog).getByText("Enter a time.");
  expect(sent).toEqual([]);
  await user.type(time, "18:30");
  await user.click(within(dialog).getByRole("button", { name: "Schedule in Buffer" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]?.[1]).toEqual({
    version: 1,
    channel_id: "ch-1",
    due_at: "2099-01-05T17:30:00.000Z",
  });
});

it("says so when the clock of the channel skips the time", async () => {
  // In Rome the clocks go from 2:00 to 3:00 on the last Sunday of March.
  answers[`GET ${POST}?version=1`] = [200, { ...OFFER, date: "2099-03-29" }];
  const { user, sent, answers: server } = openText();
  server[`POST ${POST}`] = [202, { ...DELIVERY, status: "waiting" }];
  const dialog = await dialogOf(user);
  await user.click(await within(dialog).findByRole("radio", { name: /^A post for .*29.*2099/ }));
  const time = within(dialog).getByLabelText<HTMLInputElement>("Time");
  expect(within(dialog).queryByText(/The clocks change there/)).toBeNull();
  await user.clear(time);
  await user.type(time, "02:30");
  within(dialog).getByText(/skip 02:30, so Buffer publishes it at 03:30\./);
  await user.click(within(dialog).getByRole("button", { name: "Schedule in Buffer" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  expect(sent[0]?.[1]).toMatchObject({ due_at: "2099-03-29T01:30:00.000Z" });
});

it("says why a channel takes a draft only", async () => {
  const { user } = openText();
  const dialog = await dialogOf(user);
  await user.selectOptions(await within(dialog).findByLabelText("Channel"), "ch-2");
  const plan = within(dialog).getByRole<HTMLInputElement>("radio", { name: /^A post for/ });
  expect(plan.disabled).toBe(true);
  within(dialog).getByText("Instagram takes no post without a picture.");
  within(dialog).getByText("The picture is still missing.");
});

it.each([
  [{ date: null, channels: [{ ...CHANNEL, only_draft: ["The campaign has no dates."] }] }, "The campaign has no dates."],
  [{ date: "2020-01-05" }, "Its day is over in the time zone of the channel."],
])("offers no day that nobody can plan: %o", async (changes, why) => {
  answers[`GET ${POST}?version=1`] = [200, { ...OFFER, ...changes }];
  const { user } = openText();
  const dialog = await dialogOf(user);
  const plan = await within(dialog).findByRole<HTMLInputElement>("radio", { name: /^A post for/ });
  expect(plan.disabled).toBe(true);
  within(dialog).getByText(why);
});

it("chooses no channel when none is for the platform of the post", async () => {
  answers[`GET ${POST}?version=1`] = [200, { ...OFFER, channels: [PHOTOS] }];
  const { user, sent } = openText();
  const dialog = await dialogOf(user);
  const channel = await within(dialog).findByLabelText<HTMLSelectElement>("Channel");
  expect(channel.value).toBe("");
  within(dialog).getByText("This post was written for LinkedIn, and Buffer has no such channel.");
  const send = within(dialog).getByRole<HTMLButtonElement>("button", { name: "Send draft to Buffer" });
  expect(send.disabled).toBe(true);
  expect(sent).toEqual([]);
});

it("does not send to a channel that Buffer cannot use", async () => {
  const problem = "Buffer has lost the connection to this channel.";
  answers[`GET ${POST}?version=1`] = [200, { ...OFFER, channels: [{ ...CHANNEL, problem }] }];
  const { user } = openText();
  const dialog = await dialogOf(user);
  await user.selectOptions(await within(dialog).findByLabelText("Channel"), "ch-1");
  within(dialog).getByText(problem);
  expect(
    within(dialog).getByRole<HTMLButtonElement>("button", { name: "Send draft to Buffer" }).disabled,
  ).toBe(true);
});

it("leads to Buffer when the account has no channel yet", async () => {
  answers[`GET ${POST}?version=1`] = [200, { ...OFFER, channels: [] }];
  const { user, answers: server } = openText();
  const dialog = await dialogOf(user);
  await within(dialog).findByText("Your Buffer account has no channel yet");
  const link = within(dialog).getByRole("link", { name: /^Open Buffer/ });
  expect(link.getAttribute("href")).toBe("https://publish.buffer.com");
  server[`GET ${POST}?version=1`] = [200, OFFER];
  await user.click(within(dialog).getByRole("button", { name: "Look again" }));
  await within(dialog).findByLabelText("Channel");
});

it("shows what Buffer says about the key", async () => {
  const message = "Buffer does not accept the key. It may have expired. Make a new one.";
  answers[`GET ${POST}?version=1`] = [502, refusal("service_error", message)];
  const { user } = openText();
  const dialog = await dialogOf(user);
  await within(dialog).findByText("The channels could not be loaded");
  within(dialog).getByText(message);
  await user.click(within(dialog).getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).toBeNull();
});

it.each([
  ["delivered", "This post is in Buffer already", "Draft in Buffer (post 2)"],
  ["unknown", "Nobody knows if this post arrived", "Unknown, look in Buffer (post 2)"],
] as const)("asks before it makes a second one: %s", async (status, title, name) => {
  const there: Delivery = { ...DELIVERY, status, error: status === "unknown" ? "Look there." : "" };
  answers[SENT] = [200, [there]];
  answers[`GET ${POST}?version=1`] = [200, { ...OFFER, channels: [{ ...CHANNEL, there }, PHOTOS] }];
  answers[`POST ${POST}`] = [202, { ...DELIVERY, id: "msg_2", status: "waiting" }];
  const { user, sent } = openText();
  const dialog = await dialogOf(user, name);
  await within(dialog).findByText(title);
  within(dialog).getByRole("link", { name: /^Look in Buffer/ });
  await user.click(within(dialog).getByRole("button", { name: "Send a second draft to Buffer" }));
  await waitFor(() => expect(sent).toHaveLength(1));
  // It says which one the person has seen, so that a second tab cannot do the same.
  expect(sent[0]?.[1]).toEqual({ version: 1, channel_id: "ch-1", after: "msg_1" });
});

it("says who of a team has sent the post that is there", async () => {
  const there: Delivery = { ...DELIVERY, sent_by: "Ada Kern" };
  answers[SENT] = [200, [there]];
  answers[`GET ${POST}?version=1`] = [200, { ...OFFER, channels: [{ ...CHANNEL, there }] }];
  const { user } = openText();
  const dialog = await dialogOf(user, "Draft in Buffer (post 2)");
  await within(dialog).findByText(/^Ada Kern sent it\. It went there as a draft\./);
});

it("offers nothing to press while a post is on its way", async () => {
  const there: Delivery = { ...DELIVERY, status: "waiting", next_attempt_at: "2099-07-01T10:02:00Z" };
  answers[SENT] = [200, [there]];
  answers[`GET ${POST}?version=1`] = [200, { ...OFFER, channels: [{ ...CHANNEL, there }] }];
  const { user } = openText();
  const dialog = await dialogOf(user, "Sending to Buffer (post 2)");
  await within(dialog).findByText("This post is on its way to Buffer");
  expect(within(dialog).getAllByRole("button").map((button) => button.textContent)).toEqual(["Close"]);
});

it("says that another tab was faster, and then shows what is there", async () => {
  const message = "Post 2 is in Buffer already.";
  answers[`POST ${POST}`] = [409, refusal("conflict", message)];
  const { user, answers: server } = openText();
  const dialog = await dialogOf(user);
  const send = await within(dialog).findByRole("button", { name: "Send draft to Buffer" });
  server[`GET ${POST}?version=1`] = [200, { ...OFFER, channels: [{ ...CHANNEL, there: DELIVERY }] }];
  await user.click(send);
  await within(dialog).findByText(message);
  await within(dialog).findByText("This post is in Buffer already");
});

it("sends an email to Brevo from the chosen sender, always as a draft", async () => {
  answers = answersFor(EMAILS);
  answers[`POST ${EMAIL}`] = [202, { ...DELIVERY, destination: "brevo", part: 1 }];
  const { user, sent } = openText();
  const dialog = await dialogOf(user, "Send to Brevo (email 1)");
  await user.selectOptions(await within(dialog).findByLabelText("From"), "shop@acme.test");
  within(dialog).getByText("Welcome");
  within(dialog).getByText("A bottle for you");
  expect(within(dialog).getByText("there").tagName).toBe("STRONG");
  within(dialog).getByText(/You choose there who receives it, and you send it there/);
  within(dialog).getByText(/puts no unsubscribe link in it/);
  expect(within(dialog).queryByRole("radio")).toBeNull();
  await user.click(within(dialog).getByRole("button", { name: "Send draft to Brevo" }));
  await waitFor(() => expect(sent).toEqual([[`POST ${EMAIL}`, { version: 1, sender_id: 9 }]]));
});

it("leads to Brevo when no sender is confirmed", async () => {
  answers = answersFor(EMAILS);
  answers[`GET ${EMAIL}?version=1`] = [200, { ...MAIL, senders: [] }];
  const { user } = openText();
  const dialog = await dialogOf(user, "Send to Brevo (email 1)");
  await within(dialog).findByText("Your Brevo account has no confirmed sender yet");
});

it("sends no text that is not approved, and says so", async () => {
  answers = answersFor({ ...POSTS, review: "draft", approved_at: null });
  openText();
  const panel = await screen.findByRole("complementary", { name: "Buffer" });
  within(panel).getByText("Approve version 1 to send its posts.");
  expect(screen.queryByRole("button", { name: /to Buffer/ })).toBeNull();
});

it("sends no text with changes that are not saved", async () => {
  const { user } = openText();
  await screen.findByRole("button", { name: "Send to Buffer (post 2)" });
  const [caption] = screen.getAllByRole("textbox", { name: "Caption" });
  await user.type(caption as HTMLElement, " More.");
  expect(screen.queryByRole("button", { name: /to Buffer/ })).toBeNull();
});

it("shows nothing about a service that is not connected", async () => {
  answers["GET /connectors"] = [200, { buffer: OFF, brevo: ON }];
  openText();
  await screen.findAllByRole("textbox", { name: "Caption" });
  expect(screen.queryByText(/Buffer/)).toBeNull();
});

// ------------------------------------------------------------------ In the calendar

const ENTRY = {
  tag: "social-2-v1",
  content_id: "itm-1",
  title: "Social calendar",
  version: 1,
  number: 2,
  kind: "post",
  channel: "LinkedIn",
  format: "post",
  label: "Fourth day",
  day: 4,
  date: null,
};
const CALENDAR = "GET /campaigns/cmp-1/calendar";

it("sends a post from the calendar, and shows there where it is", async () => {
  answers[CALENDAR] = [200, { start: null, entries: [ENTRY, { ...ENTRY, number: 3, tag: "social-3-v1" }] }];
  answers[SENT] = [200, [{ ...DELIVERY, part: 3, mode: "scheduled", due_at: "2099-01-05T08:00:00Z" }]];
  const { user } = openPage("/campaigns/cmp-1/calendar", answers);
  await screen.findByRole("button", { name: "Scheduled in Buffer (post 3)" });
  const dialog = await dialogOf(user);
  await within(dialog).findByLabelText("Channel");
});

it("says in the calendar which text has to be approved first", async () => {
  answers = answersFor({ ...POSTS, review: "draft", approved_at: null });
  answers[CALENDAR] = [200, { start: null, entries: [ENTRY] }];
  // What an earlier version has there stays in sight.
  answers["GET /campaigns/cmp-1"] = [
    200,
    campaignWith({ ...POSTS, review: "draft", approved_at: null }, 2),
  ];
  answers[SENT] = [200, [DELIVERY]];
  openPage("/campaigns/cmp-1/calendar", answers);
  const hint = await screen.findByText(/^Before you can send them to Buffer, approve/);
  expect(within(hint).getByRole("link").getAttribute("href")).toBe(ITEM);
  await screen.findByText("Draft in Buffer, version 1");
  expect(screen.queryByRole("button", { name: /to Buffer/ })).toBeNull();
});

// ------------------------------------------------------------------ For who may not send

const FAILED: Delivery = { ...DELIVERY, id: "msg_2", part: 1, status: "failed", error: "No." };
const VIEWER = [200, { ...SESSION, permissions: ["read"] }] satisfies Answers[string];
const EDITOR = [200, { ...SESSION, permissions: ["read", "edit"] }] satisfies Answers[string];

it.each([
  ["a viewer", VIEWER],
  ["an editor", EDITOR],
])("tells %s what is there and who can send, without a button", async (_, session) => {
  answers["GET /session"] = session;
  answers[SENT] = [200, [DELIVERY, FAILED]];
  openText();
  const panel = await screen.findByRole("complementary", { name: "Buffer" });
  await within(panel).findByText("1 post of version 1 is there.");
  within(panel).getByText("An approver can send the posts.");
  expect(screen.queryByRole("button", { name: /Buffer/ })).toBeNull();
});

it("shows an editor beside each post what became of it", async () => {
  answers["GET /session"] = EDITOR;
  answers[SENT] = [200, [DELIVERY, FAILED]];
  openText();
  await screen.findByText("Draft in Buffer");
  screen.getByText("Not sent to Buffer");
});

it("does not ask who may not approve for an approval", async () => {
  answers = answersFor({ ...POSTS, review: "draft", approved_at: null });
  answers["GET /session"] = EDITOR;
  answers[CALENDAR] = [200, { start: null, entries: [ENTRY] }];
  answers[SENT] = [200, [DELIVERY]];
  const { unmount } = openText();
  const panel = await screen.findByRole("complementary", { name: "Buffer" });
  within(panel).getByText("An approver can send the posts.");
  expect(within(panel).queryByText(/^Approve/)).toBeNull();
  unmount();
  openPage("/campaigns/cmp-1/calendar", answers);
  await screen.findByText("Draft in Buffer");
  expect(screen.queryByText(/^Before you can send them/)).toBeNull();
  expect(screen.queryByRole("button", { name: /Buffer/ })).toBeNull();
});
