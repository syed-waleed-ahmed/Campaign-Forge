import { readFileSync } from "node:fs";
import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { AUDIENCE_LIMITS, type Audience } from "../api/audiences";
import type { Campaign } from "../api/client";
import {
  audienceForm,
  audienceProblems,
  audienceState,
  audienceText,
  briefLength,
  fitsAudience,
} from "../lib/audience";
import { CAMPAIGN, TYPE, open, serve } from "../test-manage";

const AUDIENCE: Audience = {
  id: "aud-1",
  revision: 1,
  profile: {
    name: "Commuters",
    description: "People who travel to work by train.",
    criteria: ["25 to 45 years old", "lives in a city"],
    personas: [
      { name: "Mara", description: "Two hours on the train every day.", by: "model" },
    ],
  },
  brief_text:
    "People who travel to work by train.\nCriteria: 25 to 45 years old; lives in a city.\n" +
    "Mara: Two hours on the train every day.",
  campaigns: 1,
  updated_at: "2026-07-01T10:00:00Z",
};
const NEWER: Audience = { ...AUDIENCE, revision: 2, brief_text: "People who take the bus." };
const USE = { id: "aud-1", revision: 1 };
const BY_ADA =
  "The audience was changed by Ada Kern after you opened it (revision 2, yours is 1). " +
  "Your change was not saved.";
const CONFLICT: [number, unknown] = [409, { error: { type: "conflict", message: BY_ADA } }];

it("uses the limits that the server enforces", () => {
  interface Schema {
    maxLength?: number;
    maxItems?: number;
    items?: Schema;
    properties: Record<string, Schema>;
  }
  const file = readFileSync("../docs/openapi.json", "utf8");
  const { components } = JSON.parse(file) as { components: { schemas: Record<string, Schema> } };
  const text = components.schemas["AudienceText"]?.properties ?? {};
  const persona = components.schemas["PersonaText"]?.properties ?? {};
  expect({
    name: text["name"]?.maxLength,
    text: text["description"]?.maxLength,
    criteria: text["criteria"]?.maxItems,
    criterion: text["criteria"]?.items?.maxLength,
    personas: text["personas"]?.maxItems,
    personaName: persona["name"]?.maxLength,
    persona: persona["description"]?.maxLength,
  }).toEqual(AUDIENCE_LIMITS);
});

it("counts the length that the audience has in a brief", () => {
  const form = audienceForm(AUDIENCE.profile);
  expect(briefLength(form)).toBe(AUDIENCE.brief_text.length);
  expect(audienceProblems(form)).toEqual({});
  const room = AUDIENCE_LIMITS.text - AUDIENCE.brief_text.length;
  const full = { ...form, description: form.description + "x".repeat(room) };
  expect(fitsAudience(full)).toBe(true);
  const over = { ...full, description: `${full.description}y` };
  expect(audienceProblems(over).description).toBe(
    "All parts together are 1 character too long for a brief",
  );
  expect(audienceProblems({ ...form, name: "", description: "", criteria: "x\n".repeat(11) })).toEqual({
    name: "The audience needs a name",
    description: "Describe who they are",
    criteria: "11 lines, 10 fit",
  });
  const begun = { name: "Ole", description: "", by: "person" as const };
  expect(fitsAudience({ ...form, personas: [begun] })).toBe(false);
  expect(audienceText({ ...form, personas: [{ ...begun, name: " " }] }).personas).toEqual([]);
});

it("knows how the text of a brief relates to the saved audience", () => {
  const text = AUDIENCE.brief_text;
  expect(audienceState(null, text, [AUDIENCE])).toBe("own");
  expect(audienceState(USE, text, [])).toBe("gone");
  expect(audienceState(USE, `${text}\n`, [AUDIENCE])).toBe("same");
  expect(audienceState(USE, "Mine", [AUDIENCE])).toBe("edited");
  expect(audienceState(USE, text, [NEWER])).toBe("older");
});

it("lists the audiences, or says what one is for", async () => {
  const server = serve({ "GET /audiences": [200, []] });
  open("/audiences");
  expect(await screen.findByText("No audiences yet")).toBeTruthy();
  server.answers["GET /audiences"] = [200, [AUDIENCE]];
  open("/audiences");
  const link = await screen.findByRole("link", { name: "Commuters" });
  expect(link.getAttribute("href")).toBe("/audiences/aud-1");
});

it("says who wrote a persona, also after a change", async () => {
  const server = serve({
    "GET /audiences/aud-1": [200, AUDIENCE],
    "PUT /audiences/aud-1": CONFLICT,
  });
  const { user } = open("/audiences/aud-1");
  const persona = within(await screen.findByRole("group", { name: "Persona 1" }));
  expect(persona.getByText("Suggested by a model")).toBeTruthy();
  await user.type(persona.getByLabelText("About persona 1"), " She reads.");
  expect(persona.getByText("Written by a person")).toBeTruthy();

  // Another window was faster: nothing is overwritten without a decision.
  server.answers["GET /audiences/aud-1"] = [200, NEWER];
  await user.click(screen.getByRole("button", { name: "Save the audience" }));
  await screen.findByText("This audience was changed after you opened it");
  // In a team, the server says who it was.
  expect(screen.getByText(`${BY_ADA} Your changes are on this page only.`)).toBeTruthy();
  server.answers["PUT /audiences/aud-1"] = [200, { ...NEWER, revision: 3 }];
  await user.click(screen.getByRole("button", { name: "Save what is on this page" }));
  expect(await screen.findByText("Saved.")).toBeTruthy();
  expect(server.sent("PUT /audiences/aud-1")).toMatchObject({
    revision: 2,
    profile: {
      personas: [{ name: "Mara", description: "Two hours on the train every day. She reads." }],
    },
  });
});

it("starts from a campaign and keeps the authors of its personas", async () => {
  const draft = { ...AUDIENCE.profile, name: "Summer", criteria: [] };
  const server = serve({
    "GET /campaigns/cmp-1/audience-draft": [200, draft],
    "POST /audiences": [201, AUDIENCE],
    "GET /audiences/aud-1": [200, AUDIENCE],
  });
  const { router, user } = open("/audiences/new?from=cmp-1");
  await screen.findByText("Taken from the campaign. Nothing is saved yet.");
  await user.click(screen.getByRole("button", { name: "Add a persona" }));
  await user.type(screen.getByLabelText("Name of persona 2"), "Ole");
  await user.click(screen.getByRole("button", { name: "Save the audience" }));
  expect(await screen.findByText("Say something about them")).toBeTruthy();
  expect(server.asked).not.toContain("POST /audiences");
  await user.click(screen.getByRole("button", { name: /^Remove ?persona 2$/ }));
  await user.click(screen.getByRole("button", { name: "Save the audience" }));
  await waitFor(() => expect(router.state.location.pathname).toBe("/audiences/aud-1"));
  expect(server.sent("POST /audiences")).toEqual({
    from_campaign: "cmp-1",
    profile: {
      name: "Summer",
      description: draft.description,
      criteria: [],
      personas: [{ name: "Mara", description: "Two hours on the train every day." }],
    },
  });
});

// ------------------------------------------------------------------ In the brief
async function brief(campaign: Partial<Campaign>, audiences: Audience[]) {
  const saved = { ...CAMPAIGN, ...campaign };
  const server = serve({
    "GET /campaigns/cmp-1": [200, saved],
    "GET /campaign-types": [200, [TYPE]],
    "GET /brands": [200, []],
    "GET /audiences": [200, audiences],
    "PATCH /campaigns/cmp-1": [200, { ...saved, revision: 2 }],
  });
  const page = open("/campaigns/cmp-1/brief");
  await screen.findByLabelText("Product name");
  const text = () => screen.getByLabelText<HTMLTextAreaElement>("Audience").value;
  return { ...page, server, text };
}

it("fills the brief from a saved audience, but asks before it replaces a text", async () => {
  const { server, text, user } = await brief({}, [AUDIENCE]);
  const choice = await screen.findByLabelText("Or use a saved one");
  await user.selectOptions(choice, "Commuters");
  await user.click(screen.getByRole("button", { name: "Keep the text" }));
  expect(text()).toBe("Commuters");
  await user.selectOptions(choice, "Commuters");
  await user.click(screen.getByRole("button", { name: 'Use "Commuters"' }));
  expect(text()).toBe(AUDIENCE.brief_text);
  expect(screen.getByText(/The text above is a copy/)).toBeTruthy();
  await waitFor(
    () =>
      expect(server.sent("PATCH /campaigns/cmp-1")).toMatchObject({
        audience: USE,
        brief: { target_audience: AUDIENCE.brief_text },
      }),
    { timeout: 4000 },
  );
});

it("says that a saved audience has changed and changes nothing by itself", async () => {
  const text = { ...CAMPAIGN.brief, target_audience: AUDIENCE.brief_text };
  const page = await brief({ audience: USE, brief: text }, [NEWER]);
  await screen.findByText(/It has changed since. This campaign keeps the text above./);
  expect(page.text()).toBe(AUDIENCE.brief_text);
  expect(page.server.asked).not.toContain("PATCH /campaigns/cmp-1");
  await page.user.click(screen.getByRole("button", { name: "Use the new text" }));
  await page.user.click(screen.getByRole("button", { name: 'Use "Commuters"' }));
  expect(page.text()).toBe(NEWER.brief_text);
  expect(screen.queryByRole("button", { name: "Use the new text" })).toBeNull();
});

it("keeps the text of an audience that was deleted", async () => {
  const { text } = await brief({ audience: USE }, []);
  expect(await screen.findByText(/It was deleted. The text above stays./)).toBeTruthy();
  expect(text()).toBe("Commuters");
  expect(
    screen.getByRole("link", { name: "Save this audience for other campaigns" }).getAttribute("href"),
  ).toBe("/audiences/new?from=cmp-1");
});
