import { type ReactNode, useId, useState } from "react";
import type { BriefDraft, BriefOptions as Options } from "../api/client";
import { useBriefOptions } from "../api/queries";
import { entries, hasOptions, optionProblems, optionsFit, wholeNumber } from "../lib/brief";
import "./brief-options.css";
import { Field, Problem } from "./ui";

type Budget = NonNullable<BriefDraft["budget"]>;

const NOT_USED = "This type of campaign does not use it.";
const FIRST_CURRENCY = "EUR";

/** The optional fields of the brief, closed as long as none is filled in. */
export function BriefOptions({
  value,
  used,
  clash,
  onChange,
}: {
  value: BriefDraft;
  /** The fields that this type of campaign reads. */
  used: string[];
  /** Why the duration and the dates of the campaign do not agree. */
  clash?: string | null | undefined;
  onChange: (part: Partial<BriefDraft>) => void;
}) {
  const options = useBriefOptions();
  const [opened] = useState(hasOptions(value));
  // What was typed stays as it was typed. The brief gets the value of it.
  const [amount, setAmount] = useState(value.budget ? String(value.budget.amount) : "");
  const [currency, setCurrency] = useState<string>(value.budget?.currency ?? FIRST_CURRENCY);
  const [weeks, setWeeks] = useState(value.duration_weeks?.toString() ?? "");
  const [messages, setMessages] = useState(value.key_messages.join("\n"));
  const [exclusions, setExclusions] = useState(value.exclusions.join("\n"));

  const problems = optionProblems(value);
  const hint = (field: keyof BriefDraft, text: string) => (used.includes(field) ? text : NOT_USED);
  const budget = (text: string, unit: string) => {
    const number = wholeNumber(text);
    onChange({
      budget: number === null ? null : { amount: number, currency: unit as Budget["currency"] },
    });
  };
  const objective = options.data?.objectives.find((choice) => choice.id === value.objective);
  return (
    <details
      className="brief-options"
      open={opened}
      onToggle={(event) => {
        // A field that needs a change must not be out of sight.
        if (!optionsFit(value)) event.currentTarget.open = true;
      }}
    >
      <summary>Language, budget and more (optional)</summary>
      {options.error && (
        <Problem
          title="The languages and currencies could not be loaded"
          error={options.error}
          retry={() => void options.refetch()}
        />
      )}
      <Choice
        label="Language of the texts"
        hint={hint(
          "language",
          "Everything that you publish is written in it. The plan, the notes and what only your team reads, such as the purpose of an email, stay in English.",
        )}
        value={value.language ?? ""}
        choices={(options.data?.languages ?? []).map(({ tag, name }) => [tag, name])}
        onChoice={(language) => onChange({ language: language || null })}
      >
        <p className="hint" aria-live="polite">
          {coverage(options.data, value.language)}
        </p>
      </Choice>
      <Choice
        label="Main objective"
        hint={hint(
          "objective",
          objective
            ? `Success means that ${objective.result}.`
            : "What the campaign is measured by. The plan and what the texts ask for follow it.",
        )}
        value={value.objective ?? ""}
        choices={(options.data?.objectives ?? []).map(({ id, name }) => [id, name])}
        onChoice={(id) => onChange({ objective: (id || null) as BriefDraft["objective"] })}
      />
      <div className="pair">
        <Field
          label="Budget"
          hint={hint("budget", "For the whole campaign. The plan divides it among the channels.")}
          inputMode="numeric"
          value={amount}
          onText={(text) => {
            setAmount(text);
            budget(text, currency);
          }}
          error={problems.budget}
        />
        <Choice
          label="Currency"
          value={currency}
          choices={(options.data?.currencies ?? []).map((code) => [code, code])}
          required
          onChoice={(code) => {
            setCurrency(code);
            budget(amount, code);
          }}
        />
      </div>
      <Field
        label="Duration in weeks"
        className="short"
        hint={hint("duration_weeks", "The plan, the posts and the emails end within it.")}
        inputMode="numeric"
        value={weeks}
        onText={(text) => {
          setWeeks(text);
          onChange({ duration_weeks: wholeNumber(text) });
        }}
        error={problems.duration_weeks}
      />
      <p className="hint caution" aria-live="polite">
        {clash}
      </p>
      <Field
        label="Key messages"
        hint={hint(
          "key_messages",
          "What the texts must say, one per line, up to 5. Each text shows which ones it has word for word.",
        )}
        rows={3}
        value={messages}
        onText={(text) => {
          setMessages(text);
          onChange({ key_messages: entries(text) });
        }}
        error={problems.key_messages}
      />
      <Field
        label="Must not be said"
        hint={hint(
          "exclusions",
          "Words or phrases, one per line, up to 10. A text that uses exactly these words is written again.",
        )}
        rows={3}
        value={exclusions}
        onText={(text) => {
          setExclusions(text);
          onChange({ exclusions: entries(text) });
        }}
        error={problems.exclusions}
      />
    </details>
  );
}

/** What the app cannot do in the chosen language. */
function coverage(options: Options | undefined, tag: string | null): string {
  // A tag can have a region that the list does not name, such as "es-AR".
  const language = options?.languages.find(
    (known) => known.tag === tag || known.tag === tag?.split("-")[0],
  );
  if (!language || language.word_rules === "on") return "";
  return language.word_rules === "none"
    ? `The app has no word rules for ${language.name}, so it cannot note risky claims in these texts.`
    : `The word rules for ${language.name} are switched off until someone who speaks it well has read them, so the app does not note risky claims in these texts.`;
}

function Choice({
  label,
  hint,
  value,
  choices,
  required = false,
  onChoice,
  children,
}: {
  label: string;
  hint?: string;
  value: string;
  choices: [value: string, name: string][];
  required?: boolean;
  onChoice: (value: string) => void;
  children?: ReactNode;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {hint && (
        <p className="hint" id={`${id}-hint`}>
          {hint}
        </p>
      )}
      <select
        id={id}
        value={value}
        aria-describedby={hint ? `${id}-hint` : undefined}
        onChange={(event) => onChoice(event.target.value)}
      >
        {!required && <option value="">Not set</option>}
        {/* The list may still be loading, or not name this one. */}
        {value && !choices.some(([known]) => known === value) && (
          <option value={value}>{value}</option>
        )}
        {choices.map(([known, name]) => (
          <option key={known} value={known}>
            {name}
          </option>
        ))}
      </select>
      {children}
    </div>
  );
}
