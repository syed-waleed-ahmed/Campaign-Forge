import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import { BRIEF_LIMITS, CHANNELS_LIMIT, CHANNEL_LIMIT, NAME_LIMIT } from "./limits";

interface Schema {
  maxLength?: number;
  maxItems?: number;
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
