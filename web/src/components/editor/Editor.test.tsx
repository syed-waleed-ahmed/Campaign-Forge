import { act, cleanup, screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { type Data, at, listAt, placesOf, put } from "../../lib/places";
import {
  CHECK,
  EMAILS,
  SAVE,
  TEXTS,
  acceptEdit,
  contentOf,
  openText,
  refusal,
  serve,
} from "../../test-content";

const ADS = "content.ads@1";
const SOCIAL = "content.social@1";
const PLAN = "strategy.plan@1";
const COPY = "content.core_copy@1";

const group = (name: string) => screen.getByRole("group", { name });
const press = (name: string) => screen.getByRole("button", { name });
const field = (item: string, label: string) =>
  within(group(item)).getByLabelText<HTMLTextAreaElement>(label);
const choice = (item: string, label: string) =>
  within(group(item)).getByLabelText<HTMLSelectElement>(label);
const savebar = () => screen.queryByRole("region", { name: "Unsaved changes" });
/** What stands at a field, connected with it. */
const said = (control: HTMLElement) =>
  (control.getAttribute("aria-describedby") ?? "")
    .split(" ")
    .map((id) => document.getElementById(id)?.textContent)
    .join(" ");

/** Opens a text whose data is changed first. */
async function open(kind: string, change: (data: Data) => Data = (data) => data) {
  const content = contentOf(kind);
  const changed = { ...content, data: change(content.data) };
  const server = serve(changed);
  acceptEdit(server, changed);
  const user = await openText();
  const saved = () => server.sent[SAVE]?.at(-1)?.data as Data;
  return { server, user, data: changed.data, saved, content: changed };
}

it.each(Object.keys(TEXTS))("shows all of a text and changes nothing by itself: %s", async (kind) => {
  const { server, user, data, saved } = await open(kind);
  for (const rule of Object.keys(TEXTS[kind]?.limits.fields ?? {})) {
    for (const place of placesOf(data, rule)) {
      const value = at(data, place);
      if (typeof value !== "string" && typeof value !== "number") continue;
      // A word of a list is in the field of the list.
      const control =
        document.getElementById(`at-${place}`) ??
        document.getElementById(`at-${place.replace(/\.\d+$/, "")}`);
      expect((control as HTMLInputElement).value).toContain(String(value));
    }
  }
  expect(savebar()).toBeNull();
  await user.keyboard("{Control>}s{/Control}");
  expect(server.sent).toEqual({});

  // One change, and everything else goes back as it came, also what code computed.
  const [first] = screen.getAllByRole<HTMLTextAreaElement>("textbox");
  if (!first) throw new Error("There is no field.");
  await user.type(first, "!");
  await user.click(press("Save as version 2"));
  await waitFor(() => expect(savebar()).toBeNull());
  const place = first.id.replace("at-", "");
  expect(saved()).toEqual(put(data, place, `${String(at(data, place))}!`));
});

it("adds an item, and an empty field is no mistake before someone was there", async () => {
  const { user, saved, data } = await open(ADS);
  await user.click(press("Add an ad"));
  const platform = choice("Ad 3", "Platform");
  expect(document.activeElement).toBe(platform);
  expect(screen.queryByText("This cannot be empty")).toBeNull();
  expect(screen.queryByText(/need a change/)).toBeNull();

  await user.click(field("Ad 3", "Headline"));
  await user.tab();
  expect(said(field("Ad 3", "Headline"))).toBe("This cannot be empty");
  expect(said(field("Ad 3", "Primary text"))).toBe("");
  // Saving takes the user to the first gap and names all of them.
  await user.click(press("Save as version 2"));
  expect(document.activeElement).toBe(field("Ad 3", "Headline"));
  expect(screen.getByText(/^3 fields need a change: Ad 3, headline; Ad 3, primary text/)).toBeTruthy();

  await user.keyboard("New headline");
  await user.type(field("Ad 3", "Primary text"), "New text");
  await user.type(field("Ad 3", "Call to action"), "Go");
  await user.click(press("Save as version 2"));
  await waitFor(() => expect(savebar()).toBeNull());
  expect(listAt(saved(), "variants")).toEqual([
    ...listAt(data, "variants"),
    {
      platform: at(data, "variants.1.platform"),
      headline: "New headline",
      primary_text: "New text",
      description: "",
      call_to_action: "Go",
    },
  ]);
});

it("takes an item out and puts it back where it was", async () => {
  const { user, data, saved } = await open(COPY, (copy) =>
    put(copy, "headlines", ["First", "Second", "Third", "Fourth"]),
  );
  await user.click(press("Remove headline 2"));
  const back = press("Put it back");
  expect(document.activeElement).toBe(back);
  expect(back.parentElement?.textContent).toBe("Headline 2 is removed. Put it back");
  await user.click(back);
  expect(document.activeElement).toBe(press("Remove headline 2"));
  expect(savebar()).toBeNull();

  await user.click(press("Remove headline 2"));
  await user.click(press("Save as version 2"));
  await waitFor(() => expect(savebar()).toBeNull());
  expect(saved()).toEqual(put(data, "headlines", ["First", "Third", "Fourth"]));
  expect(screen.queryByText(/is removed/)).toBeNull();
});

it("moves an item with the keyboard, and the focus goes with it", async () => {
  const { user, saved } = await open(COPY, (copy) =>
    put(copy, "headlines", ["First", "Second\nwith two lines", "Third"]),
  );
  press("Move headline 1 down").focus();
  await user.keyboard("{Enter}");
  expect(document.activeElement).toBe(press("Move headline 2 down"));
  await user.keyboard("{Enter}");
  // At the end of the list there is only the way back.
  expect(document.activeElement).toBe(press("Move headline 3 up"));
  expect(screen.getByText("Headline 2 is headline 3 now.")).toBeTruthy();
  // An item keeps its lines on its way.
  await user.type(field("Headlines", "Headline 1"), "!");
  await user.click(press("Save as version 2"));
  await waitFor(() => expect(savebar()).toBeNull());
  expect(saved().headlines).toEqual(["Second\nwith two lines!", "Third", "First"]);
});

it("keeps a list within its limits and says what they are", async () => {
  const { user } = await open(ADS);
  expect(press("Remove ad 1")).toHaveProperty("disabled", true);
  expect(screen.getByText("2 ads (2 to 12)")).toBeTruthy();
  for (let number = 3; number <= 12; number++) await user.click(press("Add an ad"));
  expect(screen.getByText("12 ads (2 to 12)")).toBeTruthy();
  expect(press("Add an ad")).toHaveProperty("disabled", true);
  expect(press("Remove ad 1")).toHaveProperty("disabled", false);
});

it("follows the platform of an ad with its limits and its preview", async () => {
  const { user, saved } = await open(ADS, (ads) =>
    put(put(ads, "variants.0.platform", "instagram"), "variants.0.headline", "h".repeat(35)),
  );
  const platform = choice("Ad 1", "Platform");
  const headline = field("Ad 1", "Headline");
  expect(platform.selectedOptions[0]?.text).toBe("Instagram");
  expect(said(headline)).toBe("35 of 40 recommended");
  await user.selectOptions(platform, "Google Search");
  expect(said(headline)).toBe("5 characters over the limit of 30");
  expect(headline.getAttribute("aria-invalid")).toBe("true");
  const preview = within(group("Ad 1")).getByRole("figure");
  expect(preview.textContent).toContain(`${"h".repeat(30)}...hhhhh`);
  expect(preview.textContent).toContain("shows only the headline and the description");
  await user.click(press("Save as version 2"));
  expect(document.activeElement).toBe(headline);
  expect(saved()).toBeUndefined();

  // A platform that is not in the list, for which only the limits of the contract count.
  await user.selectOptions(platform, "Another one...");
  const name = screen.getByLabelText("Name of the platform");
  await user.type(name, "Radio");
  expect(said(headline)).toBe("");
  expect(within(group("Ad 1")).queryByRole("figure")).toBeNull();
  await user.clear(name);
  await user.type(name, "Google Shopping");
  expect(headline.getAttribute("aria-invalid")).toBe("true");
});

it("offers the channels of the campaign as platforms", async () => {
  await open(ADS);
  const names = [...choice("Ad 1", "Platform").options].map(({ text }) => text);
  expect(names).toEqual([
    "Billboards",
    "Facebook",
    "Google Search",
    "Instagram",
    "LinkedIn",
    "Online ads",
    "TikTok",
    "X",
    "Another one...",
  ]);
});

it("takes hashtags as they are typed", async () => {
  const { user, saved } = await open(SOCIAL);
  const tags = field("Post 1", "Hashtags (optional)");
  await user.clear(tags);
  await user.type(tags, "#one two,  three ");
  expect(tags.value).toBe("#one two,  three ");
  await user.click(press("Save as version 2"));
  await waitFor(() => expect(savebar()).toBeNull());
  expect(at(saved(), "posts.0.hashtags")).toEqual(["#one", "two", "three"]);
});

it("shows a refusal inside a list at its field, and one about everything above the button", async () => {
  const { server, user } = await open(PLAN);
  const second = field("Channel 1", "Channel");
  await user.type(second, "!");
  Object.defineProperty(server.answers, SAVE, {
    value: [
      422,
      refusal("invalid_edit", "The text does not fit its contract.", [
        "channels.0.kpis.0: uses the banned term 'cheap'",
        "the whole text: too many words",
      ]),
    ],
  });
  await user.click(press("Save as version 2"));
  const kpi = await waitFor(() => {
    const control = within(group("Channel 1")).getByLabelText("KPI 1");
    expect(said(control)).toBe("Uses the banned term 'cheap'");
    return control;
  });
  expect(document.activeElement).toBe(kpi);
  expect(screen.getByText(/2 fields need a change: Channel 1, KPI 1; too many words/)).toBeTruthy();
});

it("goes with an email to its new place when the server has sorted the list", async () => {
  const { server, user, content } = await open(EMAILS, (data) => {
    const [email] = listAt(data, "emails");
    const days = [2, 4, 6].map((send_day) => ({ ...(email as Data), send_day }));
    return { ...data, emails: days.map((item, index) => ({ ...item, subject: `Mail ${index}` })) };
  });
  acceptEdit(server, content, (data) => ({
    ...data,
    emails: listAt(data, "emails").toSorted(
      (a, b) => Number((a as Data).send_day) - Number((b as Data).send_day),
    ),
  }));
  const day = field("Email 3", "Sent on day");
  await user.clear(day);
  await user.type(day, "1");
  await user.keyboard("{Control>}s{/Control}");
  await waitFor(() => expect(savebar()).toBeNull());
  await waitFor(() => expect(document.activeElement).toBe(field("Email 1", "Sent on day")));
  expect(field("Email 1", "Subject line").value).toBe("Mail 2");
});

it("leads back to the text when the buttons are gone", async () => {
  const { user } = await open(COPY);
  const body = screen.getByLabelText("Body copy");
  await user.type(body, "!");
  await user.type(screen.getByLabelText(/^What did you change/), "Louder");
  await user.click(press("Save as version 2"));
  await waitFor(() => expect(savebar()).toBeNull());
  expect(document.activeElement).toBe(body);
  await user.type(body, "!");
  await user.click(press("Drop changes"));
  await user.click(press("Drop them"));
  expect(document.activeElement).toBe(screen.getByLabelText("Body copy"));
});

it("keeps what is written while the server is saving", async () => {
  const { user, server } = await open(ADS);
  let answer: (() => void) | undefined;
  const real = globalThis.fetch;
  globalThis.fetch = (async (url: string, options: RequestInit) => {
    if (url.endsWith("/versions") && options.method === "POST") {
      await new Promise<void>((resolve) => {
        answer = resolve;
      });
    }
    return real(url, options);
  }) as typeof fetch;
  await user.type(field("Ad 1", "Headline"), "!");
  await user.keyboard("{Control>}s{/Control}");
  await user.click(press("Add an ad"));
  await user.type(field("Ad 3", "Headline"), "Mine");
  act(() => answer?.());
  await screen.findByRole("button", { name: "Save as version 3" });
  expect(document.activeElement).toBe(field("Ad 3", "Headline"));
  expect(field("Ad 3", "Headline").value).toBe("Mine");
  expect(server.sent[SAVE]).toHaveLength(1);
});

it("checks a draft after a pause and says what it finds at the field", async () => {
  const { server, user } = await open(EMAILS);
  const body = field("Email 2", "Body");
  const note = { source: "claim", path: "emails.1.body", quote: "best", message: "Prove it." };
  const rule = {
    source: "brand",
    path: "emails.1.body",
    quote: "cheap",
    message: 'EcoSip never uses "cheap".',
  };
  server.answers[CHECK] = [
    200,
    {
      notes: [note, rule],
      problems: [{ path: "emails.2.body", message: "uses a banned term" }],
      key_messages: [],
    },
  ];
  await user.clear(body);
  await user.type(body, "Not cheap, the best");
  expect(server.sent[CHECK]).toBeUndefined();
  await screen.findByRole("region", { name: "To check (2)" }, { timeout: 2000 });
  // Once, with the text as it is now.
  expect(server.sent[CHECK]).toHaveLength(1);
  expect(at(server.sent[CHECK]?.[0]?.data, "emails.1.body")).toBe("Not cheap, the best");
  expect(said(body)).toBe('best Prove it.cheap EcoSip never uses "cheap".');
  expect(said(field("Email 3", "Body"))).toBe("Uses a banned term");
  expect(screen.getByText("To check: Email 2, body: best; Email 2, body: cheap")).toBeTruthy();
  expect(server.sent[SAVE]).toBeUndefined();

  // The word is gone, and so is the note, before the server has said so.
  await user.type(body, "{Backspace}");
  expect(screen.queryByText("Prove it.")).toBeNull();
  expect(said(body)).toBe('cheap EcoSip never uses "cheap".');
  await user.clear(body);
  expect(screen.queryByRole("region", { name: /To check/ })).toBeNull();
});

it("throws an old answer away", async () => {
  const { server, user } = await open(EMAILS);
  const body = field("Email 1", "Body");
  let answer: ((response: Response) => void) | undefined;
  const slow = new Promise<Response>((resolve) => {
    answer = resolve;
  });
  const real = globalThis.fetch;
  let checks = 0;
  globalThis.fetch = ((url: string, options: RequestInit) =>
    url.endsWith("/check") && ++checks === 1 ? slow : real(url, options)) as typeof fetch;
  await user.type(body, " first");
  await waitFor(() => expect(checks).toBe(1), { timeout: 2000 });
  await user.type(body, " second");
  const note = { source: "claim", path: "emails.0.body", quote: "first", message: "Old." };
  await act(async () => {
    answer?.(new Response(JSON.stringify({ notes: [note], problems: [], key_messages: [] })));
    await slow;
  });
  await waitFor(() => expect(server.sent[CHECK]).toHaveLength(1), { timeout: 2000 });
  expect(said(body)).toBe("");
});

it("says that a draft could not be checked, and saves it all the same", async () => {
  const { server, user } = await open(EMAILS);
  server.answers[CHECK] = [429, refusal("rate_limited", "Too many requests.")];
  await user.type(field("Email 1", "Body"), "!");
  await screen.findByText(/^What to check is not up to date\. Too many/, {}, { timeout: 2000 });
  await user.click(press("Save as version 2"));
  await waitFor(() => expect(savebar()).toBeNull());
  expect(screen.queryByText(/not up to date/)).toBeNull();
});

it("shows a share that code computes only as long as it is true", async () => {
  const { user } = await open(PLAN);
  const share = `${String(at(TEXTS[PLAN]?.data, "channels.0.share_percent"))}%`;
  expect(within(group("Channel 1")).getByText(share)).toBeTruthy();
  const weight = field("Channel 1", "Weight");
  await user.clear(weight);
  await user.type(weight, "9");
  expect(within(group("Channel 1")).getByText("Computed when you save")).toBeTruthy();
});

it("divides a budget by its own weights, and asks for none without a budget", async () => {
  const { user, data } = await open(PLAN);
  const { amount, currency } = at(data, "budget") as { amount: number; currency: string };
  const shares = listAt(data, "channels").map((channel) => (channel as Data).budget_amount);
  expect(shares.reduce<number>((sum, share) => sum + Number(share), 0)).toBe(amount);
  const first = `${currency} ${Number(shares[0]).toLocaleString("en")}`;
  expect(within(group("Channel 1")).getByText(first)).toBeTruthy();
  const weight = field("Channel 1", "Weight in the budget");
  await user.clear(weight);
  await user.type(weight, "11");
  expect(said(weight)).toBe("A whole number from 0 to 10");
  // The share of the effort has other weights.
  expect(within(group("Channel 1")).getAllByText("Computed when you save")).toHaveLength(1);
  cleanup();

  const rules = Object.entries(TEXTS[PLAN]?.limits.fields ?? {});
  const fields = Object.fromEntries(rules.filter(([path]) => !path.endsWith("budget_weight")));
  const plain = contentOf(PLAN, { data: put(data, "budget", null), limits: { fields, cases: [] } });
  serve(plain);
  await openText();
  expect(screen.queryByLabelText("Weight in the budget")).toBeNull();
  expect(screen.queryByText("Share of the budget")).toBeNull();
});

it("shows where a text is cut off, and what people read instead of a missing one", async () => {
  const { user } = await open(EMAILS, (data) =>
    put(put(data, "emails.0.preview_text", ""), "emails.0.body", "Hello,\n\nwe have news."),
  );
  const inbox = within(group("Email 1")).getByRole("figure");
  expect(inbox.textContent).toContain("Hello, we have news.");
  expect(inbox.textContent).toContain("Without a preview text");
  await user.type(field("Email 1", "Preview text (optional)"), "p".repeat(91));
  expect(inbox.textContent).toContain(`${"p".repeat(90)}...p`);
  expect(inbox.textContent).not.toContain("Without a preview text");
});

it("drops everything when asked to, also what was typed into a new item", async () => {
  const { user, data } = await open(ADS);
  await user.click(press("Add an ad"));
  await user.type(field("Ad 1", "Headline"), "!");
  await user.click(press("Drop changes"));
  await user.click(press("Drop them"));
  expect(savebar()).toBeNull();
  expect(screen.queryByRole("group", { name: "Ad 3" })).toBeNull();
  expect(field("Ad 1", "Headline").value).toBe(at(data, "variants.0.headline"));
});
