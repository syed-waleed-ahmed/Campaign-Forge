/** The lengths of the brief's fields. A test compares them with docs/openapi.json. */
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
