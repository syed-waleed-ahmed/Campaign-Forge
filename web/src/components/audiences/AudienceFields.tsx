import { AUDIENCE_LIMITS, type Persona } from "../../api/audiences";
import {
  type AudienceForm,
  audienceProblems,
  briefLength,
  personaProblems,
} from "../../lib/audience";
import { Field, Tag } from "../ui";

const AUTHORS: Record<Persona["by"], string> = {
  person: "Written by a person",
  model: "Suggested by a model",
  demo: "Simulated, from the offline demo",
};

/** Every field of an audience. */
export function AudienceFields({
  form,
  checked,
  onChange,
}: {
  form: AudienceForm;
  checked: boolean;
  onChange: (part: Partial<AudienceForm>) => void;
}) {
  const problems = checked ? audienceProblems(form) : {};
  const length = briefLength(form);
  return (
    <>
      <Field
        label="Name"
        hint="How you find it again. It does not go into the brief."
        value={form.name}
        onText={(name) => onChange({ name })}
        max={AUDIENCE_LIMITS.name}
        error={problems.name}
        required
      />
      <Field
        label="Description"
        hint="Who they are, what they need and what holds them back."
        rows={4}
        value={form.description}
        onText={(description) => onChange({ description })}
        error={problems.description}
        required
      />
      <Field
        label="Criteria"
        hint="What tells who belongs to them: an age, a place, a job. One on each line."
        rows={3}
        value={form.criteria}
        onText={(criteria) => onChange({ criteria })}
        error={problems.criteria}
      />
      <h2>Personas</h2>
      <p className="hint">Typical people of this audience, each in a few sentences.</p>
      <Personas
        value={form.personas}
        checked={checked}
        onChange={(personas) => onChange({ personas })}
      />
      {length > AUDIENCE_LIMITS.text * 0.8 && (
        <p className={length > AUDIENCE_LIMITS.text ? "error" : "hint"} role="status">
          {length} of {AUDIENCE_LIMITS.text} characters, all parts together. More does not fit into
          a brief.
        </p>
      )}
    </>
  );
}

function Personas({
  value,
  checked,
  onChange,
}: {
  value: Persona[];
  checked: boolean;
  onChange: (personas: Persona[]) => void;
}) {
  // Whoever changes a suggestion has written it. The server decides it in the same way.
  const change = (number: number, part: Partial<Persona>) =>
    onChange(value.map((one, at) => (at === number ? { ...one, ...part, by: "person" } : one)));
  return (
    <>
      {value.map((persona, number) => {
        const problems = checked ? personaProblems(persona) : {};
        return (
          // They have no id, and one that is removed takes its number along.
          <fieldset key={number} className="repeated">
            <legend className="hidden">Persona {number + 1}</legend>
            <Tag>{AUTHORS[persona.by]}</Tag>
            <Field
              label={`Name of persona ${number + 1}`}
              value={persona.name}
              onText={(name) => change(number, { name })}
              max={AUDIENCE_LIMITS.personaName}
              error={problems.name}
            />
            <Field
              label={`About persona ${number + 1}`}
              rows={3}
              value={persona.description}
              onText={(description) => change(number, { description })}
              max={AUDIENCE_LIMITS.persona}
              error={problems.description}
            />
            <button type="button" onClick={() => onChange(value.filter((_, at) => at !== number))}>
              Remove<span className="hidden"> persona {number + 1}</span>
            </button>
          </fieldset>
        );
      })}
      {value.length < AUDIENCE_LIMITS.personas && (
        <button
          type="button"
          onClick={() => onChange([...value, { name: "", description: "", by: "person" }])}
        >
          Add a persona
        </button>
      )}
    </>
  );
}
