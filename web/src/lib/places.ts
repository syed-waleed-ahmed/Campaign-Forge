/** The data of a text, as the contract of its kind has it. */
export type Data = Record<string, unknown>;

/** A place in it is written like `emails.0.subject`. The rules of the server say `emails[].subject`. */
export function ruleOf(place: string): string {
  return place.replace(/\.\d+(?=\.|$)/g, "[]");
}

/** The same list items as in `place`, in another rule: `ads[].b` of `ads.2.a` is `ads.2.b`. */
export function besideOf(place: string, rule: string): string {
  const numbers = place.match(/(?<=\.)\d+(?=\.|$)/g) ?? [];
  let next = 0;
  return rule.replaceAll("[]", () => `.${numbers[next++] ?? 0}`);
}

/** The page of a text, opened at one of its fields. */
export function addressOf(campaign: string, text: string, place = ""): string {
  return `/campaigns/${campaign}/content/${text}${place && `#${place}`}`;
}

export function join(...parts: (string | number)[]): string {
  return parts.filter((part) => part !== "").join(".");
}

export function at(data: unknown, place: string): unknown {
  let value = data;
  for (const part of place.split(".")) {
    if (typeof value !== "object" || value === null) return undefined;
    value = (value as Data)[part];
  }
  return value;
}

export function textAt(data: unknown, place: string): string {
  const value = at(data, place);
  return typeof value === "string" ? value : "";
}

export function listAt(data: unknown, place: string): unknown[] {
  const value = at(data, place);
  return Array.isArray(value) ? value : [];
}

/** Every place that a rule is about, in the order of the text. */
export function placesOf(data: unknown, rule: string): string[] {
  let places = [""];
  for (const step of rule.split(/\.|(?=\[\])/)) {
    places = places.flatMap((place) =>
      step === "[]" ? listAt(data, place).map((_, index) => join(place, index)) : [join(place, step)],
    );
  }
  return places;
}

/** A copy of `data` with `value` at `place`. Everything else stays the same object. */
export function put(data: Data, place: string, value: unknown): Data {
  return putIn(data, place.split("."), value) as Data;
}

function putIn(whole: unknown, [name, ...rest]: string[], value: unknown): unknown {
  if (name === undefined) return value;
  if (Array.isArray(whole)) {
    return whole.map((item: unknown, index) => (String(index) === name ? putIn(item, rest, value) : item));
  }
  const object = whole as Data;
  return { ...object, [name]: putIn(object[name], rest, value) };
}

export function moved<T>(list: T[], from: number, to: number): T[] {
  const rest = list.filter((_, index) => index !== from);
  return [...rest.slice(0, to), ...list.slice(from, from + 1), ...rest.slice(to)];
}

/**
 * Where an item of a list went when the server sorted the list: the one with the most in common.
 * An item can come back with other spaces or with values that code computed.
 */
export function followed(item: unknown, list: unknown[], index: number): number {
  const common = (other: unknown) =>
    Object.entries(item as Data).filter(([name, value]) => same(value, (other as Data)[name]))
      .length;
  let best = index;
  list.forEach((other, candidate) => {
    if (common(other) > common(list[best] ?? {})) best = candidate;
  });
  return best;
}

/** Whether two values are the same text. Text at the end that nobody sees does not count. */
export function same(a: unknown, b: unknown): boolean {
  if (typeof a === "string" && typeof b === "string") return a.trim() === b.trim();
  return JSON.stringify(a) === JSON.stringify(b);
}
