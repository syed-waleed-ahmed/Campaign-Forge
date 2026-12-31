/**
 * What answers the pages in the public preview (ADR-068): the recorded campaign, and what a
 * visitor does to its texts. It is all in memory, so a reload brings the recorded texts back.
 *
 * Nothing here judges a text. The notes and limits were recorded, and new words are not checked.
 */
import type { Activity } from "../src/api/activity";
import type {
  Backend,
  Campaign,
  CampaignList,
  Comparison,
  Content,
  Note,
  Version,
} from "../src/api/client";
import { holds } from "../src/lib/check";
import { FORMS, named, placeLabel } from "../src/lib/forms";
import { type Data, join, listAt, put, ruleOf } from "../src/lib/places";

/** What scripts/record_preview.py wrote: the answers of a real server by path and query. */
export interface Sample {
  answers: Record<string, unknown>;
  /** The downloads: their names in the folder `sample`. */
  files: Record<string, string>;
}

/** A visitor asked for something that the preview does not have. */
class Refused extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

const NEEDS_APP = "This needs the installed app. The preview has no server.";

export function createBackend(sample: Sample, base: string): Backend {
  const desk = new Desk(sample.answers);
  return {
    send: (method, path, { body }) => {
      try {
        const data = method === "GET" ? desk.read(path) : desk.change(method, path, body as Data);
        return Promise.resolve({ status: 200, data });
      } catch (error) {
        if (!(error instanceof Refused)) throw error;
        const { status, message } = error;
        const answer = { type: "preview", message, details: [], request_id: null };
        return Promise.resolve({ status, data: { error: answer } });
      }
    },
    fileUrl: (path) => `${base}sample/${sample.files[ordered(path)] ?? "not-recorded"}`,
  };
}

/** The recording has the parts of a query in the order of the alphabet. */
function ordered(path: string): string {
  const [place = "", query] = path.split("?");
  if (!query) return place;
  const parts = new URLSearchParams(query);
  parts.sort();
  return `${place}?${parts.toString()}`;
}

/** One text of the campaign, as its address names it. */
interface Text {
  /** Its path. */
  path: string;
  campaign: string;
  id: string;
}

class Desk {
  /** Every answer, and what the visitor changed in them. */
  private readonly answers: Map<string, unknown>;
  /** The notes of each version, with those on words that the visitor marked as right. */
  private readonly notes = new Map<string, Note[]>();

  constructor(recorded: Record<string, unknown>) {
    this.answers = new Map(Object.entries(recorded));
  }

  read(path: string): unknown {
    const key = ordered(path);
    if (this.answers.has(key)) return this.answers.get(key);
    const compared = /^(.+)\/compare\?new=(\d+)&old=(\d+)$/.exec(key);
    if (compared) {
      const [, text = "", newer, old] = compared;
      return compare(this.version(text, Number(old)), this.version(text, Number(newer)));
    }
    throw new Refused(404, "The preview has no recording of this.");
  }

  change(method: string, path: string, body: Data): Content {
    const [, textPath = "", campaign = "", id = "", what = ""] =
      /^((\/campaigns\/[^/]+)\/content\/([^/]+))\/(.+)$/.exec(path) ?? [];
    const text = { path: textPath, campaign, id };
    const [, restored] = /^versions\/(\d+)\/restore$/.exec(what) ?? [];
    const [, number] = /^approval\?version=(\d+)$/.exec(what) ?? [];
    const [, mark] = /^accepted\/(.+)$/.exec(what) ?? [];
    if (method === "POST") {
      if (what === "versions") return this.edit(text, body["data"] as Data, String(body["note"]));
      if (what === "approval") return this.approve(text, Number(body["version"]), true);
      if (what === "accepted") return this.accept(text, String(body["quote"]));
      if (what === "check") throw new Refused(501, "The preview does not check new words.");
      if (restored) return this.restore(text, Number(restored));
    }
    if (method === "DELETE") {
      if (number) return this.approve(text, Number(number), false);
      if (mark) return this.unaccept(text, mark);
    }
    throw new Refused(501, NEEDS_APP);
  }

  private edit(text: Text, data: Data, note: string): Content {
    const from = this.newest(text.path);
    const kept = inOrder(from.kind, data);
    const edited = { ...from, data: kept };
    // Where the key messages stand now is for the server to say. The notes are looked at below.
    const unknown = { key_messages: [], html: readable(edited) };
    return this.add(text, { ...edited, ...unknown }, "edited", note);
  }

  private restore(text: Text, number: number): Content {
    return this.add(text, this.version(text.path, number), "restored", "");
  }

  /** Makes a text the newest version. */
  private add(text: Text, from: Content, origin: Version["origin"], note: string): Content {
    const newest = this.newest(text.path);
    const number = newest.newest_version + 1;
    const version: Version = {
      number,
      origin,
      restored_from: origin === "restored" ? from.version.number : null,
      note,
      simulated: from.version.simulated,
      model: null,
      created_at: new Date().toISOString(),
      saved_by: null,
    };
    // A note stays true as long as its words are still there.
    const notes = this.allNotes(from).filter((found) => holds(found, from.data));
    const review = from.review && "draft";
    // No critic has read what a person saved.
    const saved = { ...from, version, notes, review, approved_at: null, critic: null };
    this.write(address(text.path, number), saved);
    this.update<Version[]>(`${text.path}/versions`, (versions) => [version, ...versions]);
    this.each(text, (content) => ({ ...content, newest_version: number }));
    this.mark(text, newest.accepted);
    this.log(text, origin === "restored" ? "text_restored" : "text_edited", number, note);
    return this.newest(text.path);
  }

  private approve(text: Text, number: number, approved: boolean): Content {
    this.update<Content>(address(text.path, number), (content) => ({
      ...content,
      review: approved ? "approved" : "draft",
      approved_at: approved ? new Date().toISOString() : null,
    }));
    this.log(text, approved ? "text_approved" : "approval_withdrawn", number, "");
    return this.version(text.path, number);
  }

  private accept(text: Text, quote: string): Content {
    const { accepted } = this.newest(text.path);
    this.mark(text, [...accepted, { id: crypto.randomUUID(), quote, everywhere: false }]);
    return this.newest(text.path);
  }

  private unaccept(text: Text, id: string): Content {
    this.mark(
      text,
      this.newest(text.path).accepted.filter((mark) => mark.id !== id),
    );
    return this.newest(text.path);
  }

  /** Words that a person marked as right have no note in any version of the text. */
  private mark(text: Text, accepted: Content["accepted"]): void {
    this.each(text, (content) => ({
      ...content,
      accepted,
      notes: this.allNotes(content).filter(
        (note) => !(note.can_accept && accepted.some(({ quote }) => quote === note.quote)),
      ),
    }));
  }

  private allNotes(content: Content): Note[] {
    const key = `${content.id} ${content.version.number}`;
    const known = this.notes.get(key) ?? content.notes;
    this.notes.set(key, known);
    return known;
  }

  private each(text: Text, change: (content: Content) => Content): void {
    for (const { number } of this.read(`${text.path}/versions`) as Version[]) {
      this.update(address(text.path, number), change);
    }
  }

  /** Puts a change where the other pages find it: the campaign, the list and the history. */
  private log(text: Text, kind: Activity["kind"], version: number, note: string): void {
    const at = new Date().toISOString();
    const newest = this.newest(text.path);
    const { number, origin, simulated, created_at } = newest.version;
    this.update<Campaign>(text.campaign, (campaign) => ({
      ...campaign,
      updated_at: at,
      content: campaign.content.map((item) =>
        item.id === text.id
          ? {
              ...item,
              version: number,
              origin,
              simulated,
              critic_passed: newest.critic?.passed ?? null,
              outdated: newest.outdated,
              outdated_by: newest.outdated_by,
              review: newest.review,
              updated_at: created_at,
            }
          : item,
      ),
    }));
    const id = text.campaign.replace("/campaigns/", "");
    for (const key of [...this.answers.keys()].filter((key) => /^\/campaigns(\?|$)/.test(key))) {
      this.update<CampaignList>(key, (list) => ({
        ...list,
        campaigns: list.campaigns.map((campaign) =>
          campaign.id === id ? { ...campaign, updated_at: at } : campaign,
        ),
      }));
    }
    this.update<{ entries: Activity[] }>(`${text.campaign}/activity`, (page) => {
      const [last] = page.entries;
      const nothing = { run_id: null, status: null, open_points: null, fields: [] };
      const none = {
        ...{ fact: null, before: null, after: null, copy_of: null },
        ...{ destination: null, part: null },
      };
      const entry = { ...nothing, ...none, by: "person" as const, person: null };
      const now = { ...entry, id: (last?.id ?? 0) + 1, at, kind, item_id: text.id, version, note };
      return { ...page, entries: [now, ...page.entries] };
    });
  }

  private version(path: string, number: number): Content {
    return this.read(address(path, number)) as Content;
  }

  private newest(path: string): Content {
    const [version] = this.read(`${path}/versions`) as Version[];
    return this.version(path, version?.number ?? 0);
  }

  private write(key: string, answer: unknown): void {
    this.answers.set(key, answer);
  }

  private update<T>(key: string, change: (answer: T) => T): void {
    this.write(key, change(this.read(key) as T));
  }
}

function address(path: string, number: number): string {
  return `${path}?version=${number}`;
}

/** Posts and emails are kept in the order of their day, as their form says. */
function inOrder(kind: string, data: Data): Data {
  let kept = data;
  for (const part of named(FORMS[kind] ?? [])) {
    if (part.part !== "items" || !part.sorted) continue;
    const day = named(part.parts).find((field) => field.part === "number")?.name ?? "";
    const items = listAt(data, part.name) as Data[];
    const sorted = items.toSorted((a, b) => Number(a[day]) - Number(b[day]));
    kept = put(kept, part.name, sorted);
  }
  return kept;
}

/** Every single text and number in the data of a text that a person can change. */
function fieldsOf({ data, limits }: Content): Map<string, string> {
  const fields = new Map<string, string>();
  const walk = (value: unknown, place: string) => {
    if (typeof value === "object" && value !== null) {
      for (const [name, part] of Object.entries(value)) walk(part, join(place, name));
    } else if ((typeof value === "string" || typeof value === "number") && value !== "") {
      if (ruleOf(place) in limits.fields) fields.set(place, String(value));
    }
  };
  walk(data, "");
  return fields;
}

/** A plain comparison: in each field one piece is replaced by another. The server finds more. */
export function compare(old: Content, newer: Content): Comparison {
  const [before, after] = [fieldsOf(old), fieldsOf(newer)];
  const changes: Comparison["changes"] = [];
  let same = 0;
  for (const path of new Set([...after.keys(), ...before.keys()])) {
    const [was, is] = [before.get(path), after.get(path)];
    if (was === is) {
      same += 1;
      continue;
    }
    changes.push({
      path,
      change: was === undefined ? "added" : is === undefined ? "removed" : "changed",
      segments: segments(was ?? "", is ?? ""),
    });
  }
  return { old: old.version, new: newer.version, changes, same };
}

function segments(old: string, now: string): Comparison["changes"][number]["segments"] {
  const [a, b] = [old.split(/(?<=\s)/), now.split(/(?<=\s)/)];
  const most = Math.min(a.length, b.length);
  let start = 0;
  while (start < most && a[start] === b[start]) start += 1;
  let end = 0;
  while (end < most - start && a[a.length - 1 - end] === b[b.length - 1 - end]) end += 1;
  const parts = [
    { op: "same" as const, text: a.slice(0, start).join("") },
    { op: "removed" as const, text: a.slice(start, a.length - end).join("") },
    { op: "added" as const, text: b.slice(start, b.length - end).join("") },
    { op: "same" as const, text: a.slice(a.length - end).join("") },
  ];
  return parts.filter(({ text }) => text);
}

/** An edited text for reading: its fields one below the other. */
function readable(content: Content): string {
  return [...fieldsOf(content)]
    .map(([place, text]) => {
      const lines = text.split(/\n+/).map((line) => `<p>${escaped(line)}</p>`);
      return `<h3>${escaped(placeLabel(content.kind, place))}</h3>${lines.join("")}`;
    })
    .join("\n");
}

function escaped(text: string): string {
  return text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}
