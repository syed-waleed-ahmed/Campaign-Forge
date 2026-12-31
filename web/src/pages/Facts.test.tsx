import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { FactSheet, OldBrief, OldText } from "../api/facts";
import { CAMPAIGN, FACT, SHEET, open, refusal, serve } from "../test-campaign";

const FACTS = "/campaigns/cmp-1/facts";
const OLD: OldText = {
  content_id: "itm-1",
  title: "Blog article",
  version: 2,
  places: [
    { path: "sections.0.body", before: "It costs ", quote: "€29", after: ".", replacement: "€35" },
  ],
};
const BRIEF: OldBrief = {
  revision: 4,
  places: [
    {
      path: "product_description",
      before: "Steel, ",
      quote: "29 EUR",
      after: "",
      replacement: "35 EUR",
    },
    {
      path: "key_messages.1",
      before: "Only ",
      quote: "29 EUR",
      after: "",
      replacement: "35 EUR",
    },
  ],
};
const withFacts = (...facts: FactSheet["facts"]): FactSheet => ({ ...SHEET, facts });
const button = (name: string | RegExp) => screen.getByRole("button", { name });

it("says what the sheet is for when it is empty, and adds the first fact", async () => {
  const server = serve({ [`POST ${FACTS}`]: [201, withFacts(FACT)] });
  const user = open("facts");
  await user.click(await screen.findByRole("button", { name: "Add a fact" }));
  expect(screen.getByText(/What your texts may state/)).toBeTruthy();
  expect(document.activeElement).toBe(screen.getByLabelText("Name"));

  // Nothing is sent before it is complete.
  await user.click(button("Save"));
  expect(screen.getByText("Give it a name")).toBeTruthy();
  expect(server.sent).toEqual([]);
  await user.type(screen.getByLabelText("Name"), "Price");
  await user.type(screen.getByLabelText("Value"), "35 EUR");
  await user.click(button("Save"));

  await screen.findByText("Price is saved.");
  const values = { label: "Price", kind: "price", value: "35 EUR", source: "", replaces: null };
  expect(server.sent).toEqual([[`POST ${FACTS}`, values]]);
  expect(document.activeElement).toBe(button("Add a fact"));
});

it("shows at the value why the server cannot read it", async () => {
  serve({
    [`POST ${FACTS}`]: [
      422,
      refusal("invalid_edit", "The value cannot be used.", ["value: Write one price."]),
    ],
  });
  const user = open("facts");
  await user.click(await screen.findByRole("button", { name: "Add a fact" }));
  await user.type(screen.getByLabelText("Name"), "Price");
  await user.type(screen.getByLabelText("Value"), "cheap");
  await user.click(button("Save"));
  await screen.findByText("Write one price.");
  expect(document.activeElement).toBe(screen.getByLabelText("Value"));
  await user.type(screen.getByLabelText("Value"), "!");
  expect(screen.queryByText("Write one price.")).toBeNull();
});

it("does not overwrite a fact that was changed in another window", async () => {
  const newer = { ...FACT, value: "39 EUR", revision: 3 };
  // In a team, the server says who it was.
  const BY_ADA =
    "The fact 'Price' was changed by Ada Kern after you opened it. Your change was not saved.";
  const server = serve({
    [`GET ${FACTS}`]: [
      [200, withFacts(FACT)],
      [200, withFacts(newer)],
    ],
    [`PUT ${FACTS}/fct-1`]: [
      [409, refusal("conflict", BY_ADA)],
      [200, withFacts({ ...newer, value: "40 EUR", revision: 4 })],
    ],
  });
  const user = open("facts");
  await user.click(await screen.findByRole("button", { name: "Edit Price" }));
  const value = screen.getByLabelText<HTMLInputElement>("Value");
  await user.clear(value);
  await user.type(value, "40 EUR");
  await user.click(button("Save"));
  // The value is the one of the fact now, whatever it was when the server refused.
  await screen.findByText(`${BY_ADA} It is now Price: 39 EUR.`);
  expect(value.value).toBe("40 EUR");
  await user.click(button("Go on with mine"));
  await user.click(button("Save"));
  await screen.findByText("Price is saved.");
  expect(server.sent.map(([, body]) => (body as { revision: number }).revision)).toEqual([2, 3]);
});

it("keeps what was typed when the fact was removed in another window", async () => {
  const server = serve({
    [`GET ${FACTS}`]: [
      [200, withFacts(FACT)],
      [200, SHEET],
    ],
    [`PUT ${FACTS}/fct-1`]: [404, refusal("not_found", "Unknown fact.")],
    [`POST ${FACTS}`]: [201, withFacts({ ...FACT, id: "fct-2" })],
  });
  const user = open("facts");
  await user.click(await screen.findByRole("button", { name: "Edit Price" }));
  await user.type(screen.getByLabelText("Source (optional)"), " of March");
  await user.click(button("Save"));
  await screen.findByText("This fact was removed after you opened it");
  await user.click(button("Add it again"));
  await user.click(button("Save"));
  await screen.findByText("Price is saved.");
  expect(server.sent[1]).toEqual([
    `POST ${FACTS}`,
    { label: "Price", kind: "price", value: "35 EUR", source: "Price list of March", replaces: null },
  ]);
});

it("lists the texts with an older value and replaces it in each of them", async () => {
  const second = { ...OLD, content_id: "itm-2", title: "Emails", version: 5 };
  const sheet = withFacts({ ...FACT, old_texts: [OLD, second] });
  const server = serve({
    [`GET ${FACTS}`]: [
      [200, sheet],
      [200, withFacts({ ...FACT, old_texts: [second] })],
    ],
    [`POST ${FACTS}/fct-1/replace`]: [
      [201, {}],
      [409, refusal("conflict", "The text was changed after you opened it.")],
    ],
  });
  const user = open("facts");
  const old = await screen.findByRole("region", { name: "Price is now 35 EUR" });
  expect(within(old).getAllByText("€29")).toHaveLength(2);
  await user.click(within(old).getByRole("button", { name: "Replace in 2 texts" }));

  // One text was edited meanwhile. That is said, and it does not stop the other one.
  await screen.findByText("Emails was not changed");
  expect(screen.getByText("1 text says 35 EUR now.")).toBeTruthy();
  await waitFor(() => expect(within(old).queryByText("Blog article")).toBeNull());
  expect(server.sent).toEqual([
    [`POST ${FACTS}/fct-1/replace`, { revision: 2, content_id: "itm-1", base_version: 2 }],
    [`POST ${FACTS}/fct-1/replace`, { revision: 2, content_id: "itm-2", base_version: 5 }],
  ]);
});

it("replaces the older value in the brief too, and says what follows", async () => {
  const changed = { ...CAMPAIGN, revision: 5 };
  const server = serve({
    [`GET ${FACTS}`]: [
      [200, withFacts({ ...FACT, old_brief: BRIEF, old_texts: [OLD] })],
      [200, withFacts(FACT)],
    ],
    [`POST ${FACTS}/fct-1/replace-in-brief`]: [200, changed],
    [`POST ${FACTS}/fct-1/replace`]: [201, {}],
  });
  const user = open("facts");
  const old = await screen.findByRole("region", { name: "Price is now 35 EUR" });
  const [brief] = within(old).getAllByRole("listitem");
  if (!brief) throw new Error("There is no item.");
  expect(within(brief).getByRole("link", { name: "Brief" }).getAttribute("href")).toBe(
    "/campaigns/cmp-1/brief",
  );
  expect(within(brief).getByText("Product description")).toBeTruthy();
  expect(within(brief).getByText("Key messages")).toBeTruthy();
  expect(within(brief).getByText(/^Texts that depend on it then answer an older brief\./)).toBeTruthy();
  const place = within(old).getByRole("link", { name: "Section 1, text" });
  expect(place.getAttribute("href")).toBe("/campaigns/cmp-1/content/itm-1#sections.0.body");

  await user.click(within(old).getByRole("button", { name: "Replace in the brief and 1 text" }));
  await screen.findByText("The brief and 1 text say 35 EUR now.");
  expect(server.sent).toEqual([
    [`POST ${FACTS}/fct-1/replace-in-brief`, { revision: 2, campaign_revision: 4 }],
    [`POST ${FACTS}/fct-1/replace`, { revision: 2, content_id: "itm-1", base_version: 2 }],
  ]);
});

it("says that the brief was changed meanwhile", async () => {
  serve({
    [`GET ${FACTS}`]: [200, withFacts({ ...FACT, old_brief: BRIEF })],
    [`POST ${FACTS}/fct-1/replace-in-brief`]: [409, refusal("conflict", "Changed meanwhile.")],
  });
  const user = open("facts");
  await user.click(await screen.findByRole("button", { name: "Replace in the brief" }));
  await screen.findByText("The brief was not changed");
  expect(screen.getByText("Changed meanwhile.")).toBeTruthy();
  expect(screen.queryByText(/say 35 EUR now|says 35 EUR now/)).toBeNull();
});

it("offers no replacement where the new value does not fit the words", async () => {
  const places = [{ path: "body", before: "", quote: "twenty-nine", after: "", replacement: null }];
  serve({ [`GET ${FACTS}`]: [200, withFacts({ ...FACT, old_texts: [{ ...OLD, places }] })] });
  open("facts");
  expect(await screen.findByText("Change this one by hand.")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^Replace/ })).toBeNull();
});

it("takes a newer value for a figure of the brief", async () => {
  const given = {
    source: "brief" as const,
    field: "product_description",
    kind: "price" as const,
    value: "29 EUR",
    replaced_by: null,
  };
  const server = serve({
    [`GET ${FACTS}`]: [200, { ...SHEET, given: [given] }],
    [`POST ${FACTS}`]: [
      201,
      {
        facts: [{ ...FACT, old_texts: [OLD], old_brief: BRIEF }],
        given: [{ ...given, replaced_by: "fct-1" }],
      },
    ],
  });
  const user = open("facts");
  await user.click(await screen.findByRole("button", { name: "New value for 29 EUR" }));
  await user.type(screen.getByLabelText("Name"), "Price");
  await user.type(screen.getByLabelText("Value"), "35 EUR");
  await user.click(button("Save"));
  await screen.findByText("Price is saved. The brief and 1 text have an older value.");
  expect(server.sent[0]?.[1]).toMatchObject({ kind: "price", replaces: "29 EUR" });
});

it("asks before a fact is removed", async () => {
  const server = serve({
    [`GET ${FACTS}`]: [200, withFacts(FACT)],
    [`DELETE ${FACTS}/fct-1?revision=2`]: [200, SHEET],
  });
  const user = open("facts");
  await user.click(await screen.findByRole("button", { name: "Remove Price" }));
  await user.click(button("Keep it"));
  expect(server.sent).toEqual([]);
  await user.click(button("Remove Price"));
  await user.click(button("Remove it"));
  await screen.findByText("Price is removed.");
});
