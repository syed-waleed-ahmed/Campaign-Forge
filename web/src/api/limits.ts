/** The lengths of the fields. A test compares them with docs/openapi.json. */
export const BRIEF_LIMITS = {
  product_name: 200,
  product_description: 4000,
  target_audience: 2000,
  goal: 500,
  tone: 500,
} as const;
export const NAME_LIMIT = 200;
export const CHANNEL_LIMIT = 60;
export const CHANNELS_LIMIT = 25;
/** The optional fields of the brief. */
export const OPTION_LIMITS = {
  key_messages: 5,
  exclusions: 10,
  entry: 200,
  duration_weeks: 52,
  budget: 1_000_000_000_000,
} as const;
export const FACT_LIMITS = { label: 120, value: 500, source: 500 } as const;
export const REASON_LIMIT = 500;
export const SOURCE_LIMITS = { title: 200, text: 20_000, url: 2000 } as const;
