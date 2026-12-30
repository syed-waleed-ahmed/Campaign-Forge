import type { AudienceProfile } from "../../api/audiences";
import type { BrandProfile } from "../../api/brands";
import type { Campaign } from "../../api/client";
import { useBriefOptions } from "../../api/queries";
import { BRIEF_LABELS } from "../../lib/text";
import { Notice } from "../ui";
import "./details.css";

type Row = [label: string, value: string | string[] | null | undefined];

/** For somebody who may read it and not change it. A field without a value is left out. */
function Details({ rows }: { rows: Row[] }) {
  return (
    <dl className="details panel">
      {rows
        .filter(([, value]) => value && value.length > 0)
        .map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>
              {Array.isArray(value) ? (
                <ul>
                  {value.map((line, number) => (
                    <li key={number}>{line}</li>
                  ))}
                </ul>
              ) : (
                value
              )}
            </dd>
          </div>
        ))}
    </dl>
  );
}

/** In the place of a form for something new. */
export function OnlyEditors({ what }: { what: string }) {
  return <Notice title={`You cannot make ${what}`}>An editor can do it.</Notice>;
}

export function BriefDetails({
  campaign,
  type,
  channels,
}: {
  campaign: Campaign;
  /** The names of the type and of the channels, as the form has them. */
  type: string;
  channels: string[];
}) {
  const options = useBriefOptions().data;
  const { brief, brand } = campaign;
  const { objective, budget, duration_weeks: weeks, language } = brief;
  return (
    <Details
      rows={[
        ["Type", type],
        ["Brand", brand && (brand.name ?? "It was deleted")],
        [BRIEF_LABELS.product_name, brief.product_name],
        [BRIEF_LABELS.product_description, brief.product_description],
        [BRIEF_LABELS.target_audience, brief.target_audience],
        [BRIEF_LABELS.goal, brief.goal],
        [BRIEF_LABELS.tone, brief.tone],
        [BRIEF_LABELS.channels, channels.join(", ")],
        [
          BRIEF_LABELS.language,
          options?.languages.find(({ tag }) => tag === language)?.name ?? language,
        ],
        [
          BRIEF_LABELS.objective,
          options?.objectives.find(({ id }) => id === objective)?.name ?? objective,
        ],
        [
          BRIEF_LABELS.budget,
          budget && `${new Intl.NumberFormat("en").format(budget.amount)} ${budget.currency}`,
        ],
        [BRIEF_LABELS.duration_weeks, weeks?.toString()],
        [BRIEF_LABELS.key_messages, brief.key_messages],
        [BRIEF_LABELS.exclusions, brief.exclusions],
      ]}
    />
  );
}

export function BrandDetails({ brand }: { brand: BrandProfile }) {
  return (
    <Details
      rows={[
        ["Voice", brand.voice],
        ["Tone words", brand.tone_words],
        ["Audience", brand.audience],
        ["Values", brand.values],
        ["Always", brand.guidelines],
        ["Never", brand.avoid],
        ["Words to use", brand.preferred_terms],
        ["Banned words", brand.banned_terms],
        ["Required sentences", brand.disclaimers?.map(({ text }) => text)],
        ["Visual style", brand.visual_style],
      ]}
    />
  );
}

export function AudienceDetails({ audience }: { audience: AudienceProfile }) {
  return (
    <Details
      rows={[
        ["Description", audience.description],
        ["Criteria", audience.criteria],
        ...audience.personas.map(({ name, description }): Row => [name || "Persona", description]),
      ]}
    />
  );
}
