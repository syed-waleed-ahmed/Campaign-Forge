import { DISCLAIMERS_LIMIT, DISCLAIMER_LIMIT, type PublishedText } from "../../api/brands";
import type { BrandForm } from "../../lib/brand";
import { Field } from "../ui";

export const TEXT_KINDS: Record<PublishedText, string> = {
  ads: "Ads",
  social: "Social posts",
  email: "Emails",
  landing: "Landing page",
  product: "Product descriptions",
  article: "Article",
  repurposed: "Repurposed content",
};
type Entries = BrandForm["disclaimers"];

/** The sentences that texts must contain word for word, and which texts need each one. */
export function Disclaimers({
  value,
  onChange,
}: {
  value: Entries;
  onChange: (entries: Entries) => void;
}) {
  const change = (number: number, part: Partial<Entries[number]>) =>
    onChange(value.map((entry, at) => (at === number ? { ...entry, ...part } : entry)));
  return (
    <>
      {value.map((entry, number) => (
        // The entries have no id, and only the last ones come and go.
        <fieldset key={number} className="repeated">
          <legend className="hidden">Required sentence {number + 1}</legend>
          <Field
            label={`Sentence ${number + 1}`}
            value={entry.text}
            onText={(text) => change(number, { text })}
            max={DISCLAIMER_LIMIT}
            rows={2}
          />
          <div className="choices" role="group" aria-label={`Texts that need sentence ${number + 1}`}>
            {(Object.keys(TEXT_KINDS) as PublishedText[]).map((kind) => (
              <label key={kind}>
                <input
                  type="checkbox"
                  checked={entry.required_in.includes(kind)}
                  onChange={(event) =>
                    change(number, {
                      required_in: event.target.checked
                        ? [...entry.required_in, kind]
                        : entry.required_in.filter((other) => other !== kind),
                    })
                  }
                />
                {TEXT_KINDS[kind]}
              </label>
            ))}
          </div>
          {entry.required_in.length === 0 && (
            <p className="hint">Without a choice, every published text needs it.</p>
          )}
          <button
            type="button"
            onClick={() => onChange(value.filter((_, at) => at !== number))}
          >
            Remove<span className="hidden"> sentence {number + 1}</span>
          </button>
        </fieldset>
      ))}
      {value.length < DISCLAIMERS_LIMIT && (
        <button type="button" onClick={() => onChange([...value, { text: "", required_in: [] }])}>
          Add a sentence
        </button>
      )}
    </>
  );
}
