import { useMutation } from "@tanstack/react-query";
import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { ApiError, conflictWords, isConflict, isGone } from "../api/client";
import {
  type Fact,
  type FactKind,
  type FactSheet,
  type FactValues,
  factsApi,
  useRefresh,
} from "../api/facts";
import { FACT_LIMITS } from "../api/limits";
import { Field, Notice, Problem, focusProblem } from "./ui";

export const KINDS: Record<FactKind, { name: string; hint: string }> = {
  price: { name: "Price", hint: "With its currency, such as 29 EUR." },
  percentage: { name: "Percentage", hint: "Such as 20%." },
  rating: { name: "Rating", hint: "Such as 4.8/5." },
  date: { name: "Date", hint: "With the name of the month, such as 1 March 2027." },
  number: { name: "Number", hint: "And what it counts, such as 48,000 riders or 24 hours." },
  claim: { name: "Approved claim", hint: "The exact words. They get no note in your texts." },
};

/** A fact that is being entered or changed. */
export interface Draft {
  /** The fact as it was when the form was opened, or `null` for a new one. */
  fact: Fact | null;
  /** The revision that the change starts from. */
  base: number;
  values: FactValues;
  /** A value of the brief that this one takes the place of. */
  replaces: string | null;
}

export function valuesOf(fact: Fact): FactValues {
  return { label: fact.label, kind: fact.kind, value: fact.value, source: fact.source };
}

/** Whether the form still says what it said when it was opened. */
export function sameValues({ fact, values }: Draft): boolean {
  if (!fact) return !values.label.trim() && !values.value.trim() && !values.source.trim();
  return (Object.keys(values) as (keyof FactValues)[]).every((name) => values[name] === fact[name]);
}

export function FactForm({
  campaign,
  draft,
  current,
  onChange,
  onSaved,
  onClose,
}: {
  campaign: string;
  draft: Draft;
  /** The fact as the server has it now. */
  current: Fact | null;
  onChange: (draft: Draft) => void;
  onSaved: (sheet: FactSheet, draft: Draft) => void;
  onClose: () => void;
}) {
  const { fact, base, values, replaces } = draft;
  const refresh = useRefresh(campaign);
  const form = useRef<HTMLFormElement>(null);
  const [checked, setChecked] = useState(false);
  const [attempts, setAttempts] = useState(0);
  const gone = fact !== null && current === null;
  const outrun = gone || (current !== null && current.revision !== base);

  const save = useMutation({
    mutationFn: () =>
      fact
        ? factsApi.update(campaign, fact.id, { ...values, revision: base })
        : factsApi.add(campaign, { ...values, replaces }),
    onSuccess: (sheet) => onSaved(sheet, draft),
    onError: (error) => {
      if (isConflict(error) || isGone(error)) refresh();
      setAttempts((number) => number + 1);
    },
  });
  // After the render that marks the field.
  useEffect(() => {
    if (attempts > 0) focusProblem(form.current);
  }, [attempts]);

  const refused = save.error instanceof ApiError ? save.error.details : [];
  // The server says who was first. What the fact is now comes from the fact itself, because
  // it can have changed again since the server said so.
  const told = [
    conflictWords(save.error),
    current && `It is now ${current.label}: ${current.value}.`,
  ]
    .filter(Boolean)
    .join(" ");
  const problem = (name: "label" | "value", missing: string) => {
    if (checked && !values[name].trim()) return missing;
    return refused.find((detail) => detail.startsWith(`${name}: `))?.slice(name.length + 2);
  };
  const labelProblem = problem("label", "Give it a name");
  const valueProblem = problem("value", "Enter the value");

  const change = (part: Partial<FactValues>) => {
    // What the server said was about the values before.
    if (save.error && !isConflict(save.error)) save.reset();
    onChange({ ...draft, values: { ...values, ...part } });
  };
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (save.isPending || outrun) return;
    setChecked(true);
    if (values.label.trim() && values.value.trim() && fits(values)) save.mutate();
    else setAttempts(attempts + 1);
  };

  const title = fact ? `Change ${fact.label}` : replaces ? `A newer value for ${replaces}` : "New fact";
  return (
    <form ref={form} className="factform" aria-label={title} onSubmit={submit} noValidate>
      {!fact && <h3>{title}</h3>}
      <div className="cells">
        <Field
          label="Name"
          hint="Such as price, or guarantee."
          value={values.label}
          onText={(label) => change({ label })}
          max={FACT_LIMITS.label}
          error={labelProblem}
          autoFocus={!fact}
          required
        />
        <div className="field">
          <label htmlFor="fact-kind">Kind</label>
          <p className="hint">What to look for.</p>
          <select
            id="fact-kind"
            value={values.kind}
            onChange={(event) => change({ kind: event.target.value as FactKind })}
          >
            {(Object.keys(KINDS) as FactKind[]).map((kind) => (
              <option key={kind} value={kind}>
                {KINDS[kind].name}
              </option>
            ))}
          </select>
        </div>
        <Field
          label="Value"
          hint={KINDS[values.kind].hint}
          value={values.value}
          onText={(value) => change({ value })}
          max={FACT_LIMITS.value}
          error={valueProblem}
          autoFocus={fact !== null}
          required
        />
        <Field
          label="Source (optional)"
          hint="Where you can check it."
          value={values.source}
          onText={(source) => change({ source })}
          max={FACT_LIMITS.source}
        />
      </div>
      {outrun && (
        <Notice
          kind="error"
          title={`This fact was ${gone ? "removed" : "changed"} after you opened it`}
          actions={
            <>
              <button
                type="button"
                onClick={() => {
                  save.reset();
                  onChange(
                    current ? { ...draft, base: current.revision } : { ...draft, fact: null },
                  );
                }}
              >
                {gone ? "Add it again" : "Go on with mine"}
              </button>
              <button type="button" onClick={onClose}>
                Drop mine
              </button>
            </>
          }
        >
          {told || null}
        </Notice>
      )}
      {save.error && !outrun && !labelProblem && !valueProblem && (
        <Problem title="The fact was not saved" error={save.error} />
      )}
      <div className="actions">
        <button type="submit" className="primary" disabled={save.isPending || outrun}>
          {save.isPending ? "Saving..." : "Save"}
        </button>
        <button type="button" onClick={onClose}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function fits(values: FactValues): boolean {
  return (Object.keys(FACT_LIMITS) as (keyof typeof FACT_LIMITS)[]).every(
    (name) => values[name].length <= FACT_LIMITS[name],
  );
}
