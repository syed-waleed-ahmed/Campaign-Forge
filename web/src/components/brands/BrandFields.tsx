import { BRAND_TEXTS } from "../../api/brands";
import type { BrandForm, ListName, Problems, TextName } from "../../lib/brand";
import { Field } from "../ui";
import { Disclaimers } from "./Disclaimers";

const LINES = "One on each line.";

/** Every field of a brand profile. */
export function BrandFields({
  form,
  problems,
  onChange,
}: {
  form: BrandForm;
  problems: Problems;
  onChange: (part: Partial<BrandForm>) => void;
}) {
  const field = (name: TextName | ListName) => ({
    value: form[name],
    onText: (text: string) => onChange({ [name]: text }),
    error: problems[name],
  });
  return (
    <>
      <Field label="Name" {...field("name")} required />
      <Field
        label="Voice"
        hint="Two or three sentences on how the brand sounds."
        rows={3}
        {...field("voice")}
        required
      />
      <Field label="Tone words" hint={`For example: warm. ${LINES}`} rows={3} {...field("tone_words")} />
      <Field label="Audience" hint="Who the brand speaks to." {...field("audience")} />
      <Field label="Values" hint={LINES} rows={3} {...field("values")} />
      <Field
        label="Always"
        hint={`What every text does. ${LINES}`}
        rows={3}
        {...field("guidelines")}
      />
      <Field label="Never" hint={`What no text does. ${LINES}`} rows={3} {...field("avoid")} />
      <h2>Words</h2>
      <Field
        label="Words to use"
        hint={`The writers use them where they fit. ${LINES}`}
        rows={3}
        {...field("preferred_terms")}
      />
      <Field
        label="Banned words"
        hint={`Generated texts must not have them. In your own edits they are marked. ${LINES}`}
        rows={3}
        {...field("banned_terms")}
      />
      <h2>Required sentences</h2>
      <p className="hint">
        For example a legal notice. The brand check looks for them word for word.
      </p>
      <Disclaimers
        value={form.disclaimers}
        onChange={(disclaimers) => onChange({ disclaimers })}
      />
      <h2>Look</h2>
      <Field
        label="Visual style"
        hint="For the ideas for images."
        rows={2}
        max={BRAND_TEXTS.visual_style}
        {...field("visual_style")}
      />
    </>
  );
}
