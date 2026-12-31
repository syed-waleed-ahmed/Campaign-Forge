import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { CampaignType } from "../../api/client";
import type { Source, Sources } from "../../api/sources";
import { openPage } from "../../pages/open-page";
import { CAMPAIGN, open, refusal, serve } from "../../test-campaign";
import { type Answer, SESSION } from "../../test-content";

const PAGE = "GET /campaigns/cmp-1/sources";
const ADD = "POST /campaigns/cmp-1/sources";
const INTERVIEW: Source = {
  id: "src-1",
  title: "Interview",
  text: "The old one leaks.",
  url: "https://example.org/a",
  dated: "2026-05-03",
  characters: 18,
  read_characters: 18,
  revision: 2,
  updated_at: "2026-07-01T10:00:00Z",
};
const NONE: Sources = {
  campaign_revision: 4,
  sources: [],
  max_sources: 10,
  read_by: ["Audience research", "Market research"],
  read_limit: 6000,
  read_url_limit: 200,
};
const ONE: Sources = { ...NONE, sources: [INTERVIEW] };
const TYPE: CampaignType = {
  id: CAMPAIGN.workflow,
  name: "Email sequence",
  description: "Emails",
  deliverables: [],
  takes_brand: false,
  brief_options: [],
};

/** The page of the brief, and what was sent from it. */
async function openBrief(sources: Sources, answers: Record<string, Answer | Answer[]> = {}) {
  const server = serve({
    "GET /campaign-types": [200, [TYPE]],
    "GET /brief-options": [200, { objectives: [], currencies: [], languages: [] }],
    "GET /audiences": [200, []],
    [PAGE]: [200, sources],
    ...answers,
  });
  const user = open("brief");
  const part = within(await screen.findByRole("region", { name: "Sources" }));
  await part.findByText(/^(No sources yet|Read as evidence by|This type of campaign)/);
  return { server, user, part };
}

type Part = Awaited<ReturnType<typeof openBrief>>["part"];
const textOf = (part: Part) => part.getByLabelText<HTMLTextAreaElement>("Text");
const fileOf = (part: Part) => part.getByLabelText(/^Text file/);

it("adds a text that was pasted, and says what reads it", async () => {
  const { server, user, part } = await openBrief(NONE);
  expect(part.getByText(/^No sources yet\. Add a customer interview/)).toBeTruthy();
  await user.click(part.getByRole("button", { name: "Add a source" }));
  expect(document.activeElement).toBe(part.getByLabelText("Title"));

  await user.click(part.getByRole("button", { name: "Save" }));
  expect(part.getByText("Give it a title")).toBeTruthy();
  expect(part.getByText("Paste the text, or choose a file")).toBeTruthy();
  expect(server.sent).toEqual([]);

  await user.type(part.getByLabelText("Title"), "Interview");
  await user.click(textOf(part));
  await user.paste("The old one leaks.");
  expect(part.getByText("18 of 20,000 characters")).toBeTruthy();
  server.answers[ADD] = [201, { ...ONE, campaign_revision: 5 }];
  server.answers[PAGE] = [200, { ...ONE, campaign_revision: 5 }];
  await user.click(part.getByRole("button", { name: "Save" }));
  await part.findByText("Interview is saved.");
  expect(server.sent).toEqual([
    [ADD, { title: "Interview", text: "The old one leaks.", url: "", dated: null }],
  ]);
  expect(part.getByText("Read as evidence by: audience research and market research.")).toBeTruthy();
  expect(part.getByText("18 characters, read whole")).toBeTruthy();
  expect(document.activeElement).toBe(part.getByRole("button", { name: "Add a source" }));
});

it("reads a text file in the browser", async () => {
  const { server, user, part } = await openBrief(NONE);
  await user.click(part.getByRole("button", { name: "Add a source" }));
  await user.upload(fileOf(part), new File(["\ufeffOne\r\ntwo\r\n"], "Survey May.txt"));
  await part.findByText("The text is from Survey May.txt.");
  expect(textOf(part).value).toBe("One\ntwo");
  expect(part.getByLabelText("Title")).toHaveProperty("value", "Survey May");

  // The title is of the person now, and another file does not change it.
  await user.type(part.getByLabelText("Title"), " 2026");
  await user.upload(fileOf(part), new File(["# Three"], "notes.md"));
  await waitFor(() => expect(textOf(part).value).toBe("# Three"));
  expect(part.getByLabelText("Title")).toHaveProperty("value", "Survey May 2026");
  expect(server.sent).toEqual([]);
});

it("refuses a file that is no text, and keeps what is there", async () => {
  const { user, part } = await openBrief(NONE);
  await user.click(part.getByRole("button", { name: "Add a source" }));
  await user.type(textOf(part), "Typed");
  for (const [content, name, message] of [
    [new Uint8Array([0xff, 0xfe, 0x41, 0x00]), "utf16.txt", "is not a text file in UTF-8"],
    ["a\0b", "table.txt", "is not a text file in UTF-8"],
    [" \n", "empty.md", "has no text"],
    ["x".repeat(400_001), "book.txt", "is too big: 20,000 characters fit"],
  ] as const) {
    await user.upload(fileOf(part), new File([content], name));
    await part.findByText(new RegExp(`^${name} ${message}`));
    expect(textOf(part).value).toBe("Typed");
  }
});

it("does not save or cut a text that is too long", async () => {
  const { server, user, part } = await openBrief(NONE);
  await user.click(part.getByRole("button", { name: "Add a source" }));
  await user.upload(fileOf(part), new File(["x".repeat(20_010)], "long.txt"));
  await part.findByText("10 characters over the limit of 20000");
  expect(textOf(part).value).toHaveLength(20_010);
  expect(
    part.getByText(/^This text is longer than the 6,000 bytes that a request has room for\./),
  ).toBeTruthy();
  await user.click(part.getByRole("button", { name: "Save" }));
  expect(document.activeElement).toBe(textOf(part));
  expect(server.sent).toEqual([]);
});

it("says at each source how much of it is read", async () => {
  const long = {
    ...INTERVIEW,
    id: "src-2",
    title: "Study",
    text: "x".repeat(18_000),
    characters: 18_000,
    read_characters: 5982,
  };
  const { user, part } = await openBrief({ ...ONE, sources: [INTERVIEW, long] });
  expect(part.getByText("18 characters, read whole")).toBeTruthy();
  expect(part.getByText("Only the first 5,982 of 18,000 characters are read")).toBeTruthy();
  expect(
    part.getByText(
      /^A request has room for 6,000 bytes of all sources together, with their titles and addresses: /,
    ),
  ).toBeTruthy();
  await user.click(part.getByRole("button", { name: "Edit Interview" }));
  expect(
    part.getByText(
      /^All sources together are longer than the 6,000 bytes that a request has room for\./,
    ),
  ).toBeTruthy();
});

it("counts the room of a text as a request does, in bytes", async () => {
  const { user, part } = await openBrief(NONE);
  await user.click(part.getByRole("button", { name: "Add a source" }));
  await user.click(textOf(part));
  // A character of Japanese has three bytes.
  await user.paste("\u3042".repeat(2000));
  expect(part.getByText("2,000 of 20,000 characters")).toBeTruthy();
  expect(part.queryByText(/longer than the 6,000 bytes/)).toBeNull();
  await user.paste("\u3042");
  expect(
    part.getByText(/^This text is longer than the 6,000 bytes that a request has room for\./),
  ).toBeTruthy();
});

it("says how much of a long address is read, or that none is", async () => {
  const page = { ...INTERVIEW, url: `https://example.org/${"u".repeat(300)}` };
  const { part } = await openBrief({ ...ONE, sources: [INTERVIEW, { ...page, id: "src-2" }] });
  expect(
    part.getAllByText(/\. Only the first 200 characters of the address are read$/),
  ).toHaveLength(1);
  expect(part.queryByText(/do not read the addresses/)).toBeNull();
});

it("says that the steps of a type read no address", async () => {
  const readers = { read_by: ["Keyword research", "Blog writer"], read_limit: 3000 };
  const { part } = await openBrief({ ...ONE, ...readers, read_url_limit: 0 });
  expect(
    part.getByText(
      "Read as evidence by: keyword research and blog writer. These steps do not read the addresses.",
    ),
  ).toBeTruthy();
  expect(part.queryByText(/characters of the address are read/)).toBeNull();
});

it("says so when nothing of a text is read", async () => {
  const { part } = await openBrief({ ...ONE, sources: [{ ...INTERVIEW, read_characters: 0 }] });
  expect(part.getByText("None of its 18 characters are read: there is no room left")).toBeTruthy();
});

it("saves the brief with the revision that a changed source gave the campaign", async () => {
  const { server, user, part } = await openBrief(ONE, {
    "DELETE /campaigns/cmp-1/sources/src-1?revision=2": [200, { ...NONE, campaign_revision: 5 }],
    "PATCH /campaigns/cmp-1": [200, { ...CAMPAIGN, revision: 6 }],
  });
  await user.click(part.getByRole("button", { name: "Remove Interview" }));
  server.answers[PAGE] = [200, NONE];
  server.answers["GET /campaigns/cmp-1"] = [200, { ...CAMPAIGN, revision: 5 }];
  await user.click(screen.getByRole("button", { name: "Remove it" }));
  await part.findByText("Interview is removed.");
  await user.type(screen.getByLabelText("Goal"), "!");
  await screen.findByText("All changes are saved.", undefined, { timeout: 3000 });
  expect(server.sent[1]).toEqual(["PATCH /campaigns/cmp-1", expect.objectContaining({ revision: 5 })]);
});

it("does not hide that the campaign was changed somewhere else too", async () => {
  const { server, user, part } = await openBrief(ONE, {
    "DELETE /campaigns/cmp-1/sources/src-1?revision=2": [200, { ...NONE, campaign_revision: 6 }],
    "PATCH /campaigns/cmp-1": [409, refusal("conflict", "It was changed.")],
  });
  await user.click(part.getByRole("button", { name: "Remove Interview" }));
  await user.click(screen.getByRole("button", { name: "Remove it" }));
  await part.findByText("Interview is removed.");
  await user.type(screen.getByLabelText("Goal"), "!");
  await screen.findByText("This campaign was changed after you opened it", undefined, { timeout: 3000 });
  expect(server.sent[1]).toEqual(["PATCH /campaigns/cmp-1", expect.objectContaining({ revision: 4 })]);
});

it("keeps what was typed when the source was changed somewhere else", async () => {
  const change = "PUT /campaigns/cmp-1/sources/src-1";
  // In a team, the server says who it was.
  const by =
    "The source 'Interview' was changed by Ada Kern after you opened it. " +
    "Your change was not saved.";
  const { server, user, part } = await openBrief(ONE, {
    [change]: [409, refusal("conflict", by)],
  });
  await user.click(part.getByRole("button", { name: "Edit Interview" }));
  await user.type(textOf(part), " And it is heavy.");
  const newer = { ...INTERVIEW, revision: 3 };
  server.answers[PAGE] = [200, { ...ONE, sources: [newer] }];
  await user.click(part.getByRole("button", { name: "Save" }));
  await part.findByText("This source was changed after you opened it");
  part.getByText(`${by} What you see here is on this page only.`);
  expect(part.getByRole("button", { name: "Save" })).toHaveProperty("disabled", true);
  await user.click(part.getByRole("button", { name: "Go on with mine" }));
  server.answers[change] = [200, { ...ONE, campaign_revision: 5 }];
  await user.click(part.getByRole("button", { name: "Save" }));
  await part.findByText("Interview is saved.");
  expect(server.sent.map(([, body]) => (body as { revision: number }).revision)).toEqual([2, 3]);
  expect(server.sent[1]?.[1]).toMatchObject({ text: "The old one leaks. And it is heavy." });
});

it("offers to add a source again that was removed meanwhile", async () => {
  const { server, user, part } = await openBrief(ONE, {
    "PUT /campaigns/cmp-1/sources/src-1": [404, refusal("not_found", "Gone.")],
    [ADD]: [201, { ...ONE, campaign_revision: 5 }],
  });
  await user.click(part.getByRole("button", { name: "Edit Interview" }));
  await user.type(part.getByLabelText("Title"), " 2");
  server.answers[PAGE] = [200, NONE];
  await user.click(part.getByRole("button", { name: "Save" }));
  await part.findByText("This source was removed after you opened it");
  await user.click(part.getByRole("button", { name: "Add it again" }));
  await user.click(part.getByRole("button", { name: "Save" }));
  await part.findByText("Interview 2 is saved.");
  expect(server.sent[1]).toEqual([ADD, expect.objectContaining({ title: "Interview 2" })]);
});

it("says that a text is there already, and keeps what was typed", async () => {
  const said = "The campaign has this text already, as the source 'Interview'.";
  const { user, part } = await openBrief(ONE, { [ADD]: [409, refusal("conflict", said)] });
  await user.click(part.getByRole("button", { name: "Add a source" }));
  await user.type(part.getByLabelText("Title"), "A talk");
  await user.click(textOf(part));
  await user.paste("The old one leaks.");
  await user.click(part.getByRole("button", { name: "Save" }));
  await part.findByText("The source was not saved");
  expect(part.getByText(said)).toBeTruthy();
  // No change of somebody else: the form goes on.
  expect(part.queryByText(/after you opened it/)).toBeNull();
  expect(part.getByRole("button", { name: "Save" })).toHaveProperty("disabled", false);
  expect(textOf(part).value).toBe("The old one leaks.");
});

it("shows at its field that an address is none", async () => {
  const { user, part } = await openBrief(NONE, {
    [ADD]: [422, refusal("invalid_address", "The address has to start with https://.")],
  });
  await user.click(part.getByRole("button", { name: "Add a source" }));
  await user.type(part.getByLabelText("Title"), "Page");
  await user.type(textOf(part), "Cold for a day.");
  await user.type(part.getByLabelText("Address (optional)"), "ftp://example.org");
  await user.click(part.getByRole("button", { name: "Save" }));
  await part.findByText("The address has to start with https://.");
  await waitFor(() =>
    expect(document.activeElement).toBe(part.getByLabelText("Address (optional)")),
  );
  expect(part.queryByText("The source was not saved")).toBeNull();
});

it("asks before a source is dropped that is not saved", async () => {
  const { user, part } = await openBrief(NONE);
  await user.click(part.getByRole("button", { name: "Add a source" }));
  await user.type(textOf(part), "Typed");
  await user.click(screen.getByRole("link", { name: "Facts" }));
  await screen.findByText("The source that you entered is not saved.");
  await user.click(screen.getByRole("button", { name: "Stay" }));
  expect(textOf(part).value).toBe("Typed");
  await user.click(part.getByRole("button", { name: "Cancel" }));
  await user.click(screen.getByRole("link", { name: "Facts" }));
  await screen.findByRole("heading", { name: "Fact sheet" });
});

it("offers nothing that a type of campaign does not read", async () => {
  const unread = { ...NONE, read_by: [], read_limit: 0, read_url_limit: 0 };
  const { part } = await openBrief(unread);
  expect(part.queryByRole("button")).toBeNull();
});

it("says that the list is full", async () => {
  const { part } = await openBrief({ ...ONE, max_sources: 1 });
  expect(part.getByText("1 is the most. Remove one first.")).toBeTruthy();
  expect(part.getByRole("button", { name: "Add a source" })).toHaveProperty("disabled", true);
});

it("waits for a campaign that does not exist yet", async () => {
  openPage("/campaigns/new/brief", {
    "GET /campaign-types": [200, [TYPE]],
    "GET /brief-options": [200, { objectives: [], currencies: [], languages: [] }],
  });
  const part = within(await screen.findByRole("region", { name: "Sources" }));
  expect(part.getByText("Start with the brief. Then you can add sources here.")).toBeTruthy();
  expect(part.queryByRole("button")).toBeNull();
});

// ------------------------------------------------------------------ For who only reads

const READS = [200, { ...SESSION, permissions: ["read"] }] satisfies Answer;

it("shows the words of each source to somebody who cannot change them", async () => {
  const { part } = await openBrief(ONE, { "GET /session": READS });
  expect(part.getByText("Read as evidence by: audience research and market research.")).toBeTruthy();
  const words = part.getByText("The old one leaks.");
  expect(words.closest("details")?.querySelector("summary")?.textContent).toBe("Read it: Interview");
  expect(part.queryByRole("button")).toBeNull();
});

it("says who can add a source", async () => {
  const { part } = await openBrief(NONE, { "GET /session": READS });
  expect(part.getByText(/^No sources yet\. An editor can add a customer interview/)).toBeTruthy();
  expect(part.queryByRole("button")).toBeNull();
});

it("keeps what was typed when the role only reads from now on", async () => {
  const message = "A viewer can read everything, but not change it.";
  const { server, user, part } = await openBrief(ONE, {
    [ADD]: [403, refusal("forbidden", message)],
  });
  await user.click(part.getByRole("button", { name: "Add a source" }));
  await user.type(part.getByLabelText("Title"), "Survey");
  await user.type(textOf(part), "Cold water.");
  server.answers["GET /session"] = READS;
  await user.click(part.getByRole("button", { name: "Save" }));
  await part.findByText(message);
  await waitFor(() => expect(part.queryByRole("button", { name: /^(Edit|Remove)/ })).toBeNull());
  expect(textOf(part).value).toBe("Cold water.");
  await user.click(part.getByRole("button", { name: "Cancel" }));
  expect(part.queryByRole("button")).toBeNull();
});
