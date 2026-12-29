import type { Campaign } from "../api/client";
import type { Data } from "./places";
import { capital, fieldLabel } from "./text";

/**
 * How the text of each kind is written: which fields it has, what they are called and in which
 * order they come. Lengths and other rules are not here, they come from the server.
 */
interface Named {
  /** The field in the data, below the item it belongs to. */
  name: string;
  label: string;
  hint?: string;
  /** Only the team reads it. It is in English, whatever the language of the text is. */
  team?: boolean;
  /** Only a text that has this one too has the field. */
  given?: string;
}

export type Leaf = Named &
  (
    | {
        part: "text";
        /** A text that can have lines of its own, and how many of them are open at least. */
        rows?: number;
        optional?: boolean;
        /** The one that people read first. */
        lead?: boolean;
        /** Always show the length, because it decides how the text looks where it is read. */
        counted?: boolean;
        /** A longer text is fine, but people have to open it to read the end. */
        folds?: boolean;
      }
    | { part: "number" }
    | {
        part: "choice";
        options: Record<string, string>;
        /** Each value fits only one item of the list. */
        once?: boolean;
      }
    | { part: "platform" }
    /** A list of short words in one field. */
    | { part: "words"; separator: string; optional?: boolean }
    /** A part of a whole that the server computes from all weights: of the effort in percent, or
     * of the budget. */
    | { part: "share"; from: string }
  );

/** A list of single texts, such as headlines. */
export interface Lines extends Named {
  part: "lines";
  one: string;
  rows?: number;
}

/** A list of texts with fields of their own, such as ads. */
export interface Items extends Named {
  part: "items";
  one: string;
  parts: Part[];
  /** The server sorts the list, so nobody needs to move an item. */
  sorted?: boolean;
  /** What a new item takes over from the one before it. */
  carry?: string[];
  preview?: Preview;
}

/** Fields that stand next to each other when there is room. */
interface Row {
  part: "row";
  parts: Leaf[];
}

/** A part of a page with a heading of its own. */
interface Group {
  part: "group";
  label: string;
  parts: Part[];
  preview?: Preview;
}

export type Preview = "ad" | "post" | "email" | "search" | "thread";
export type Part = Leaf | Lines | Items | Row | Group;

const CALL_TO_ACTION: Leaf = { part: "text", name: "call_to_action", label: "Call to action" };
const SEARCH_DESCRIPTION = { label: "Description in search results", rows: 2, counted: true };

export const FORMS: Record<string, Part[]> = {
  "content.core_copy@1": [
    {
      part: "group",
      label: "",
      parts: [
        { part: "text", name: "tagline", label: "Tagline", lead: true },
        { part: "text", name: "primary_message", label: "Primary message", rows: 3 },
        { part: "lines", name: "headlines", label: "Headlines", one: "headline" },
        { part: "text", name: "body_copy", label: "Body copy", rows: 6 },
        CALL_TO_ACTION,
      ],
    },
  ],
  "content.ads@1": [
    {
      part: "items",
      name: "variants",
      label: "Ads",
      one: "ad",
      carry: ["platform"],
      preview: "ad",
      parts: [
        { part: "platform", name: "platform", label: "Platform" },
        { part: "text", name: "headline", label: "Headline", lead: true },
        { part: "text", name: "primary_text", label: "Primary text", rows: 3 },
        { part: "text", name: "description", label: "Description", rows: 2, optional: true },
        CALL_TO_ACTION,
      ],
    },
  ],
  "content.social@1": [
    { part: "number", name: "weeks", label: "Length in weeks" },
    {
      part: "items",
      name: "posts",
      label: "Posts",
      one: "post",
      hint: "Posts are sorted by their day when you save.",
      sorted: true,
      carry: ["platform", "day", "format"],
      preview: "post",
      parts: [
        {
          part: "row",
          parts: [
            { part: "platform", name: "platform", label: "Platform" },
            { part: "number", name: "day", label: "Day" },
            { part: "text", name: "format", label: "Format" },
          ],
        },
        { part: "text", name: "caption", label: "Caption", rows: 4, folds: true },
        {
          part: "words",
          name: "hashtags",
          label: "Hashtags",
          separator: " ",
          optional: true,
        },
        {
          part: "text",
          name: "visual_idea",
          label: "Idea for the picture (not part of the post)",
          rows: 2,
          team: true,
        },
      ],
    },
  ],
  "content.email_sequence@1": [
    { part: "text", name: "name", label: "Name of the sequence", team: true },
    {
      part: "items",
      name: "emails",
      label: "Emails",
      one: "email",
      hint: "Emails are sorted by their day when you save.",
      sorted: true,
      carry: ["send_day"],
      preview: "email",
      parts: [
        { part: "number", name: "send_day", label: "Sent on day" },
        { part: "text", name: "subject", label: "Subject line", lead: true },
        { part: "text", name: "preview_text", label: "Preview text", optional: true },
        { part: "text", name: "body", label: "Body", rows: 10 },
        CALL_TO_ACTION,
        { part: "text", name: "purpose", label: "Purpose (not part of the email)", team: true },
      ],
    },
  ],
  "content.landing_page@1": [
    {
      part: "group",
      label: "Top of the page",
      parts: [
        { part: "text", name: "headline", label: "Headline", lead: true, counted: true },
        { part: "text", name: "subheadline", label: "Subheadline", rows: 2 },
      ],
    },
    {
      part: "group",
      label: "Benefits",
      parts: [
        {
          part: "items",
          name: "benefits",
          label: "Benefits",
          one: "benefit",
          parts: [
            { part: "text", name: "title", label: "Title" },
            { part: "text", name: "text", label: "Text", rows: 2 },
          ],
        },
      ],
    },
    {
      part: "group",
      label: "Proof",
      parts: [
        {
          part: "items",
          name: "proof",
          label: "Proof",
          one: "proof point",
          hint: "A quote or a figure stays in [brackets] until you have a real one.",
          parts: [
            {
              part: "choice",
              name: "kind",
              label: "Kind",
              options: {
                testimonial: "Customer quote",
                statistic: "Figure",
                guarantee: "Guarantee",
                feature: "Product fact",
              },
            },
            { part: "text", name: "text", label: "Text", rows: 2 },
          ],
        },
      ],
    },
    {
      part: "group",
      label: "Questions and answers",
      parts: [
        {
          part: "items",
          name: "faq",
          label: "Questions and answers",
          one: "question",
          parts: [
            { part: "text", name: "question", label: "Question" },
            { part: "text", name: "answer", label: "Answer", rows: 2 },
          ],
        },
      ],
    },
    {
      part: "group",
      label: "Call to action",
      parts: [
        { part: "text", name: "cta_text", label: "Sentence above the button" },
        { part: "text", name: "cta_button", label: "Button", counted: true },
      ],
    },
  ],
  "content.product_descriptions@1": [
    {
      part: "group",
      label: "Product page",
      parts: [
        { part: "text", name: "title", label: "Title", lead: true },
        { part: "text", name: "short_description", label: "Short description", rows: 2, counted: true },
        { part: "text", name: "long_description", label: "Long description", rows: 6 },
        { part: "lines", name: "bullets", label: "Bullet points", one: "bullet point" },
      ],
    },
    {
      part: "group",
      label: "Search engines",
      preview: "search",
      parts: [
        { part: "text", name: "seo_title", label: "Title in search results", counted: true },
        { part: "text", name: "meta_description", ...SEARCH_DESCRIPTION },
      ],
    },
  ],
  "content.repurposed@1": [
    { part: "text", name: "source", label: "Made from", team: true },
    {
      part: "items",
      name: "pieces",
      label: "Pieces",
      one: "piece",
      preview: "thread",
      parts: [
        {
          part: "choice",
          name: "format",
          label: "Format",
          once: true,
          options: {
            x_thread: "Thread on X",
            linkedin_post: "LinkedIn post",
            instagram_caption: "Instagram caption",
            newsletter_blurb: "Newsletter text",
            video_script: "Video script",
            faq: "Questions and answers",
          },
        },
        { part: "text", name: "content", label: "Text", rows: 6, counted: true },
      ],
    },
  ],
  "content.article@1": [
    {
      part: "group",
      label: "Search engines",
      preview: "search",
      parts: [
        { part: "text", name: "title", label: "Title", lead: true },
        { part: "text", name: "meta_description", ...SEARCH_DESCRIPTION },
        { part: "text", name: "target_keyword", label: "Target keyword", optional: true },
      ],
    },
    {
      part: "items",
      name: "sections",
      label: "Sections",
      one: "section",
      hint: "A blank line starts a new paragraph. Markdown works, for example **bold**.",
      parts: [
        { part: "text", name: "heading", label: "Heading", lead: true },
        { part: "text", name: "body", label: "Text", rows: 10 },
      ],
    },
  ],
  "strategy.plan@1": [
    {
      part: "group",
      label: "Goals",
      parts: [
        { part: "lines", name: "objectives", label: "Objectives", one: "objective", rows: 2 },
        { part: "lines", name: "kpis", label: "KPIs", one: "KPI" },
      ],
    },
    {
      part: "group",
      label: "Channels",
      parts: [
        {
          part: "items",
          name: "channels",
          label: "Channels",
          one: "channel",
          parts: [
            {
              part: "row",
              parts: [
                { part: "text", name: "channel", label: "Channel" },
                { part: "number", name: "weight", label: "Weight" },
                { part: "share", name: "share_percent", label: "Share of the effort", from: "weight" },
              ],
            },
            {
              part: "row",
              parts: [
                {
                  part: "number",
                  name: "budget_weight",
                  label: "Weight in the budget",
                  given: "budget",
                },
                {
                  part: "share",
                  name: "budget_amount",
                  label: "Share of the budget",
                  from: "budget_weight",
                  given: "budget",
                },
              ],
            },
            { part: "text", name: "role", label: "Role", rows: 2 },
            { part: "lines", name: "kpis", label: "KPIs", one: "KPI" },
          ],
        },
      ],
    },
    {
      part: "group",
      label: "Phases",
      parts: [
        {
          part: "items",
          name: "phases",
          label: "Phases",
          one: "phase",
          parts: [
            {
              part: "row",
              parts: [
                { part: "text", name: "name", label: "Name" },
                { part: "number", name: "weeks", label: "Weeks" },
              ],
            },
            { part: "text", name: "focus", label: "Focus", rows: 2 },
            { part: "lines", name: "activities", label: "Activities", one: "activity" },
          ],
        },
      ],
    },
  ],
  "creative.visual_concepts@1": [
    {
      part: "items",
      name: "concepts",
      label: "Concepts",
      one: "concept",
      parts: [
        { part: "text", name: "name", label: "Name", lead: true },
        { part: "text", name: "description", label: "Description", rows: 3 },
        { part: "text", name: "image_prompt", label: "Image prompt", rows: 3 },
        {
          part: "row",
          parts: [
            { part: "text", name: "mood", label: "Mood" },
            { part: "text", name: "aspect_ratio", label: "Ratio (such as 4:5)" },
          ],
        },
        {
          part: "words",
          name: "palette",
          label: "Colours (separated by commas)",
          separator: ", ",
        },
      ],
    },
  ],
};

/** The parts that hold data themselves, without the groups and rows around them. */
export function named(parts: Part[]): (Leaf | Lines | Items)[] {
  return parts.flatMap((part) =>
    part.part === "group" || part.part === "row" ? named(part.parts) : [part],
  );
}

/** The place of a field as its form calls it: `variants.2.headline` is "Ad 3, headline". */
export function placeLabel(kind: string, place: string): string {
  const labels: string[] = [];
  let parts: Part[] = FORMS[kind] ?? [];
  const steps = place.split(".");
  while (steps.length > 0) {
    const part = named(parts).find((candidate) => candidate.name === steps[0]);
    if (!part) return fieldLabel(place);
    steps.shift();
    if ((part.part === "lines" || part.part === "items") && steps.length > 0) {
      labels.push(`${part.one} ${Number(steps.shift()) + 1}`);
      parts = part.part === "items" ? part.parts : [];
    } else {
      labels.push(part.label.replace(/ \(.*\)$/, ""));
      steps.length = part.part === "words" ? 0 : steps.length;
    }
  }
  return labels.map((label, index) => (index === 0 ? capital(label) : small(label))).join(", ");
}

/** The same for a text that is known by its id. */
export function labelIn(campaign: Campaign, text: string, place: string): string {
  return placeLabel(campaign.content.find(({ id }) => id === text)?.kind ?? "", place);
}

/** "Primary text" within a sentence, but still "KPIs". */
function small(label: string): string {
  return /^[A-Z][A-Z]/.test(label) ? label : label.charAt(0).toLowerCase() + label.slice(1);
}

/** Whether a text has the field of a form. */
export function has(data: Data, part: Part): boolean {
  if (part.part === "row") return part.parts.some((leaf) => has(data, leaf));
  return !("given" in part && part.given) || Boolean(data[part.given]);
}

/** A new item for a list of a text, with everything that its form asks for. */
export function blankItem(items: Items, list: unknown[], data: Data): Data {
  const last = list[list.length - 1] as Data | undefined;
  const item: Data = {};
  for (const part of named(items.parts).filter((part) => has(data, part))) {
    if (items.carry?.includes(part.name) && last) {
      item[part.name] = last[part.name];
      continue;
    }
    switch (part.part) {
      case "text":
      case "platform":
        item[part.name] = "";
        break;
      case "number":
        item[part.name] = 1;
        break;
      case "choice": {
        const taken = part.once ? list.map((other) => (other as Data)[part.name]) : [];
        const options = Object.keys(part.options);
        item[part.name] = options.find((option) => !taken.includes(option)) ?? options[0];
        break;
      }
      case "words":
        item[part.name] = [];
        break;
      case "lines":
        item[part.name] = [""];
        break;
      case "items":
      case "share":
        break; // no form has a list of items in an item, and the server computes a share
    }
  }
  return item;
}
