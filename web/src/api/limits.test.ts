import { readFileSync } from "node:fs";
import { expect, it } from "vitest";
import {
  BRIEF_LIMITS,
  CHANNELS_LIMIT,
  CHANNEL_LIMIT,
  FACT_LIMITS,
  NAME_LIMIT,
  REASON_LIMIT,
} from "./limits";

interface Schema {
  maxLength?: number;
  maxItems?: number;
  items?: Schema;
  properties: Record<string, Schema>;
}

const file = readFileSync("../docs/openapi.json", "utf8");
const { components } = JSON.parse(file) as { components: { schemas: Record<string, Schema> } };

it("uses the lengths that the server enforces", () => {
  const lengths = (schema: string, limits: Record<string, number>) => {
    const fields = components.schemas[schema]?.properties ?? {};
    return Object.fromEntries(Object.keys(limits).map((name) => [name, fields[name]?.maxLength]));
  };
  const brief = components.schemas["BriefDraft"]?.properties ?? {};
  expect(lengths("BriefDraft", BRIEF_LIMITS)).toEqual(BRIEF_LIMITS);
  expect(lengths("FactUpdate", FACT_LIMITS)).toEqual(FACT_LIMITS);
  expect(lengths("StatusRequest", { reason: REASON_LIMIT })).toEqual({ reason: REASON_LIMIT });
  expect(brief["channels"]?.maxItems).toBe(CHANNELS_LIMIT);
  expect(brief["channels"]?.items?.maxLength).toBe(CHANNEL_LIMIT);
  expect(components.schemas["CampaignCreate"]?.properties["name"]?.maxLength).toBe(NAME_LIMIT);
});
