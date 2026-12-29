import { type CSSProperties, useState } from "react";
import type { Leaf } from "../../lib/forms";
import { BLANK, roomAt } from "../../lib/limits";
import { at, listAt, placesOf, ruleOf, same, textAt } from "../../lib/places";
import { capital, words } from "../../lib/text";
import { FieldNotes } from "../Notes";
import { FieldFrame, counter } from "../ui";
import { atField, idOf, useForm } from "./form";

type Part<Name extends Leaf["part"]> = Extract<Leaf, { part: Name }>;
interface FieldProps<Name extends Leaf["part"]> {
  part: Part<Name>;
  place: string;
}

export function LeafField({ part, place }: { part: Leaf; place: string }) {
  switch (part.part) {
    case "text":
      return <TextField part={part} place={place} />;
    case "number":
      return <NumberField part={part} place={place} />;
    case "choice":
      return <ChoiceField part={part} place={place} />;
    case "platform":
      return <PlatformField part={part} place={place} />;
    case "words":
      return <WordsField part={part} place={place} />;
    case "share":
      return <Share part={part} place={place} />;
  }
}

/** What every field of the form has around its control. */
function useFrame(part: Leaf, place: string) {
  const form = useForm();
  const [left, setLeft] = useState(false);
  const [problem] = atField(
    Object.entries(form.problems).map(([path, message]) => ({ path, message })),
    place,
  ).map(({ message }) => message);
  const notes = atField(form.notes, place);
  const optional = "optional" in part && part.optional;
  return {
    form,
    /** An empty field is a mistake only after someone has been there. */
    onBlur: () => setLeft(true),
    frame: {
      id: idOf(place),
      label: optional ? `${part.label} (optional)` : part.label,
      hint: part.hint,
      error: problem === BLANK && !left && !form.tried ? undefined : problem && capital(problem),
      notes: notes.length > 0 ? <FieldNotes notes={notes} /> : undefined,
    },
  };
}

export function TextField({
  part,
  place,
  labelHidden,
}: FieldProps<"text"> & { labelHidden?: boolean }) {
  const { form, frame, onBlur } = useFrame(part, place);
  const value = textAt(form.data, place);
  // A text that has lines although its form asks for one keeps them.
  const [hadLines] = useState(value.includes("\n"));
  const oneLine = !part.rows && !hadLines;
  const room = roomAt(form.limits, form.data, place);
  const count = counter(value, room, {
    always: part.counted === true,
    folds: part.folds === true,
  });
  return (
    <FieldFrame
      {...frame}
      labelHidden={labelHidden}
      count={count}
      className={part.lead ? "leads" : undefined}
    >
      {/* It grows with the text, so nobody has to scroll in a field to read a headline. */}
      {(shared) => (
        <textarea
          {...shared}
          lang={part.team ? undefined : form.lang}
          rows={part.rows ?? 1}
          style={{ "--rows": part.rows ?? 1 } as CSSProperties}
          value={value}
          onBlur={onBlur}
          onKeyDown={(event) => {
            if (oneLine && event.key === "Enter") event.preventDefault();
          }}
          onChange={(event) => {
            const text = event.target.value;
            form.change(place, oneLine ? text.replace(/\s*\n\s*/g, " ") : text);
          }}
        />
      )}
    </FieldFrame>
  );
}

function NumberField({ part, place }: FieldProps<"number">) {
  const { form, frame, onBlur } = useFrame(part, place);
  const rule = form.limits.fields[ruleOf(place)];
  const value = Number(at(form.data, place));
  return (
    <FieldFrame {...frame} className="number">
      {(shared) => (
        <input
          type="number"
          {...shared}
          min={rule?.min ?? undefined}
          max={rule?.max ?? undefined}
          value={Number.isNaN(value) ? "" : value}
          onBlur={onBlur}
          onChange={(event) => form.change(place, event.target.valueAsNumber)}
        />
      )}
    </FieldFrame>
  );
}

function ChoiceField({ part, place }: FieldProps<"choice">) {
  const { form, frame } = useFrame(part, place);
  const value = textAt(form.data, place);
  const taken = part.once
    ? placesOf(form.data, ruleOf(place)).map((other) => textAt(form.data, other))
    : [];
  const choices = form.limits.fields[ruleOf(place)]?.choices ?? Object.keys(part.options);
  return (
    <FieldFrame {...frame}>
      {(shared) => (
        <select {...shared} value={value} onChange={(event) => form.change(place, event.target.value)}>
          {choices.map((choice) => (
            <option key={choice} value={choice} disabled={choice !== value && taken.includes(choice)}>
              {part.options[choice] ?? capital(words(choice))}
            </option>
          ))}
        </select>
      )}
    </FieldFrame>
  );
}

/** No name of a platform. */
const OTHER = " ";

/** A platform from the list, or any other name. The limits of the item follow it. */
function PlatformField({ part, place }: FieldProps<"platform">) {
  const { form, frame, onBlur } = useFrame(part, place);
  const value = textAt(form.data, place);
  const [typing, setTyping] = useState(false);
  const used = placesOf(form.saved, ruleOf(place)).map((other) => textAt(form.saved, other));
  const known = form.limits.cases.flatMap((candidate) => candidate.names);
  // The same name in other letters is one platform. The one that this text uses comes first.
  const names = new Map<string, string>();
  for (const name of [typing ? "" : value, ...used, ...known, ...form.channels]) {
    const key = name.trim().toLowerCase();
    if (key && !names.has(key)) names.set(key, name);
  }
  const shownAs = (name: string) =>
    known.find((other) => other.toLowerCase() === name.trim().toLowerCase()) ?? capital(name);
  return (
    <FieldFrame {...frame}>
      {(shared) => (
        <>
          <select
            {...(typing ? { "aria-label": part.label } : shared)}
            value={typing ? OTHER : value}
            onChange={(event) => {
              const chosen = event.target.value;
              setTyping(chosen === OTHER);
              form.change(place, chosen === OTHER ? "" : chosen);
            }}
          >
            {!typing && !value.trim() && <option value={value}>Choose a platform</option>}
            {[...names.values()]
              .sort((a, b) => shownAs(a).localeCompare(shownAs(b)))
              .map((name) => (
                <option key={name} value={name}>
                  {shownAs(name)}
                </option>
              ))}
            <option value={OTHER}>Another one...</option>
          </select>
          {typing && (
            <input
              type="text"
              {...shared}
              aria-label="Name of the platform"
              value={value}
              onBlur={onBlur}
              onChange={(event) => form.change(place, event.target.value)}
            />
          )}
        </>
      )}
    </FieldFrame>
  );
}

/** Short words in one field, such as hashtags. */
function WordsField({ part, place }: FieldProps<"words">) {
  const { form, frame, onBlur } = useFrame(part, place);
  const value = listAt(form.data, place).map(String);
  // What was typed is kept as it is, so that a space at the end does not vanish.
  const [typed, setTyped] = useState(value.join(part.separator));
  const text = same(split(typed, part.separator), value) ? typed : value.join(part.separator);
  return (
    <FieldFrame {...frame}>
      {(shared) => (
        <input
          type="text"
          {...shared}
          lang={form.lang}
          value={text}
          onBlur={onBlur}
          onChange={(event) => {
            setTyped(event.target.value);
            form.change(place, split(event.target.value, part.separator));
          }}
        />
      )}
    </FieldFrame>
  );
}

function split(text: string, separator: string): string[] {
  return text
    .split(separator.trim() || /[\s,]+/)
    .map((word) => word.trim())
    .filter(Boolean);
}

/** Read only: it changes with every weight, and the server computes it when the text is saved. */
function Share({ part, place }: FieldProps<"share">) {
  const { data, saved } = useForm();
  const rule = ruleOf(place).replace(/[^.]+$/, part.from);
  const share = at(data, place);
  const weights = (text: typeof data) => placesOf(text, rule).map((weight) => at(text, weight));
  const current = typeof share === "number" && same(weights(data), weights(saved));
  const currency = part.given && textAt(data, `${part.given}.currency`);
  return (
    <div className="field">
      <p className="label">{part.label}</p>
      <p className="value">
        {!current
          ? "Computed when you save"
          : currency
            ? `${currency} ${share.toLocaleString("en")}`
            : `${share}%`}
      </p>
    </div>
  );
}
