/** A part of a text that can be changed alone. */
export interface Part {
  /** Its place in the data, such as `emails.1`. */
  path: string;
  /** The start of its text, to tell it from the others. */
  start: string;
  /** The fields of an item. A single text has none. */
  fields: string[];
}

/** What names an item best, in this order. */
const NAMES = ["subject", "headline", "title", "name", "question", "caption", "text", "content"];
const START_LENGTH = 48;

/** The value at a place such as `emails.1.subject`. The whole data for an empty one. */
export function valueAt(data: unknown, path: string): unknown {
  let value = data;
  for (const step of path ? path.split(".") : []) {
    if (typeof value !== "object" || value === null) return undefined;
    value = (value as Record<string, unknown>)[step];
  }
  return value;
}

/** The parts that the server names, with the fields of an item below the item. */
export function groupParts(paths: string[], data: unknown): Part[] {
  const parts: Part[] = [];
  for (const path of paths) {
    const item = parts.find((part) => path.startsWith(`${part.path}.`));
    if (item) item.fields.push(path);
    else parts.push({ path, start: startOf(valueAt(data, path)), fields: [] });
  }
  return parts;
}

function startOf(value: unknown): string {
  if (typeof value === "string") return clip(value);
  if (typeof value !== "object" || value === null) return "";
  const item = value as Record<string, unknown>;
  const name = NAMES.map((field) => item[field]).find((text) => typeof text === "string" && text);
  return clip([item["platform"] ?? item["format"], name].filter(Boolean).join(": "));
}

function clip(text: string): string {
  const line = text.replace(/\s+/g, " ").trim();
  if (line.length <= START_LENGTH) return line;
  return `${line.slice(0, START_LENGTH - 3).replace(/\s+\S*$/, "")}...`;
}
