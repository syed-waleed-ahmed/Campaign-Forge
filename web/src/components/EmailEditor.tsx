import { useId } from "react";
import type { Limits } from "../api/client";
import { type Email, type EmailSequence, LAST_DAY, type Problems } from "../lib/emails";
import { Field } from "./ui";

/** All emails of a sequence, one sheet under the other, the way a reader gets them. */
export function EmailEditor({
  value,
  lang,
  limits,
  problems,
  onChange,
}: {
  value: EmailSequence;
  /** The language of the emails, for the spelling check and for screen readers. */
  lang: string | undefined;
  limits: Limits;
  problems: Problems;
  /** `place` is the field that changed, such as `emails.0.subject`. */
  onChange: (value: EmailSequence, place: string) => void;
}) {
  const change = (index: number, field: keyof Email, text: string | number) =>
    onChange(
      {
        ...value,
        emails: value.emails.map((email, i) => (i === index ? { ...email, [field]: text } : email)),
      },
      `emails.${index}.${field}`,
    );
  return value.emails.map((email, index) => (
    // The place in the list is what an email is known by: it has no id.
    <EmailSheet
      key={index}
      number={index + 1}
      email={email}
      lang={lang}
      limits={limits}
      problem={(field) => problems[`emails.${index}.${field}`]}
      onChange={(field, text) => change(index, field, text)}
    />
  ));
}

function EmailSheet({
  number,
  email,
  lang,
  limits,
  problem,
  onChange,
}: {
  number: number;
  email: Email;
  lang: string | undefined;
  limits: Limits;
  problem: (field: keyof Email) => string | undefined;
  onChange: (field: keyof Email, value: string | number) => void;
}) {
  const id = useId();
  const field = (name: Exclude<keyof Email, "send_day">) => ({
    value: email[name],
    lang,
    onText: (text: string) => onChange(name, text),
    max: limits[name]?.max,
    recommended: limits[name]?.recommended,
    error: problem(name),
  });
  const day = problem("send_day");
  return (
    <section className="sheet" aria-labelledby={id}>
      <header>
        <h3 id={id}>Email {number}</h3>
        <label>
          Sent on day{" "}
          <input
            type="number"
            min={0}
            max={LAST_DAY}
            value={Number.isNaN(email.send_day) ? "" : email.send_day}
            onChange={(event) => onChange("send_day", event.target.valueAsNumber)}
            aria-invalid={day ? true : undefined}
            aria-describedby={day ? `${id}-day` : undefined}
          />
        </label>
        {day && (
          <p className="error" id={`${id}-day`}>
            {day}
          </p>
        )}
      </header>
      <Field label="Subject line" className="subject" {...field("subject")} />
      <Field label="Preview text" {...field("preview_text")} />
      <Field label="Body" rows={12} {...field("body")} />
      <Field label="Call to action" {...field("call_to_action")} />
      <Field
        label="Purpose"
        hint="For your team. It is not part of the email."
        {...field("purpose")}
      />
    </section>
  );
}
