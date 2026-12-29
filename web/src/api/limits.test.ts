import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import {
  BRIEF_LIMITS,
  CHANNELS_LIMIT,
  CHANNEL_LIMIT,
  NAME_LIMIT,
  OPTION_LIMITS,
} from "./limits";

interface Schema {
  maxLength?: number;
  maxItems?: number;
  maximum?: number;
  anyOf?: Schema[];
  items?: Schema;
  properties: Record<string, Schema>;
}

const file = readFileSync("../docs/openapi.json", "utf8");
const { components } = JSON.parse(file) as { components: { schemas: Record<string, Schema> } };

it("uses the lengths that the server enforces", () => {
  const brief = components.schemas["BriefDraft"]?.properties ?? {};
  const lengths = Object.keys(BRIEF_LIMITS).map((field) => [field, brief[field]?.maxLength]);
  expect(Object.fromEntries(lengths)).toEqual(BRIEF_LIMITS);
  expect(brief["channels"]?.maxItems).toBe(CHANNELS_LIMIT);
  expect(brief["channels"]?.items?.maxLength).toBe(CHANNEL_LIMIT);
  expect(components.schemas["CampaignCreate"]?.properties["name"]?.maxLength).toBe(NAME_LIMIT);
});

it("uses the limits of the optional fields", () => {
  const brief = components.schemas["BriefDraft"]?.properties ?? {};
  expect({
    key_messages: brief["key_messages"]?.maxItems,
    exclusions: brief["exclusions"]?.maxItems,
    entry: brief["key_messages"]?.items?.maxLength,
    duration_weeks: brief["duration_weeks"]?.anyOf?.[0]?.maximum,
    budget: components.schemas["Budget"]?.properties["amount"]?.maximum,
  }).toEqual(OPTION_LIMITS);
});
