import type { Problems } from "../lib/emails";
import { type Fields, type Json, isFields, isLines, lineProblems, writable } from "../lib/result";
import { capital, fieldLabel, words } from "../lib/text";
import { Field } from "./ui";
import "./ResultForm.css";

interface Props {
  /** The result as it was. It decides which fields there are while someone writes. */
  saved: Json;
  value: Json;
  path: readonly (string | number)[];
  problems: Problems;
  onChange: (path: readonly (string | number)[], value: Json) => void;
}

/** A form for any result. The server knows its contract and has the last word. */
export function ResultForm(props: Omit<Props, "path"> & { saved: Fields }) {
  return (
    <div className="result-form">
      <FieldsOf {...props} path={[]} />
    </div>
  );
}

function FieldsOf({ saved, value, path, ...rest }: Props & { saved: Fields }) {
  const current = isFields(value) ? value : saved;
  return writable(saved).map((name) => (
    <Entry
      key={name}
      {...rest}
      label={capital(words(name))}
      saved={saved[name] ?? null}
      value={current[name] ?? null}
      path={[...path, name]}
    />
  ));
}

function Entry({ label, saved, value, path, problems, onChange }: Props & { label: string }) {
  const place = path.join(".");
  const rest = { problems, onChange };
  if (typeof saved === "boolean") {
    return (
      <label className="choice">
        <input
          type="checkbox"
          checked={value === true}
          onChange={(event) => onChange(path, event.target.checked)}
        />
        {label}
      </label>
    );
  }
  if (typeof saved === "number") {
    return (
      <Field
        label={label}
        type="number"
        step="any"
        className="number"
        value={typeof value === "number" ? String(value) : ""}
        onText={(text) => onChange(path, text === "" ? null : Number(text))}
        error={problems[place]}
      />
    );
  }
  if (typeof saved === "string") {
    return (
      <Field
        label={label}
        value={typeof value === "string" ? value : ""}
        onText={(text) => onChange(path, text)}
        error={problems[place]}
        {...(saved.length > 80 || saved.includes("\n") ? { rows: 3 } : {})}
      />
    );
  }
  if (Array.isArray(saved)) {
    const entries = Array.isArray(value) ? value : saved;
    if (isLines(saved)) {
      return (
        <Field
          label={label}
          hint="One entry per line"
          rows={3}
          value={entries.map((entry) => (typeof entry === "string" ? entry : "")).join("\n")}
          onText={(text) => onChange(path, text.split("\n"))}
          error={lineProblems(problems, place)}
        />
      );
    }
    return saved.map((entry, index) => {
      const at = [...path, index];
      return (
        <Item
          key={index}
          {...rest}
          label={fieldLabel(`${label}.${index}`)}
          saved={entry}
          value={entries[index] ?? null}
          path={at}
        />
      );
    });
  }
  return <Item label={label} saved={saved} value={value} path={path} {...rest} />;
}

/** A group of fields. One that holds a single field needs no frame around it. */
function Item({ label, saved, ...rest }: Props & { label: string }) {
  if (!isFields(saved)) return <Entry label={label} saved={saved} {...rest} />;
  const [only, ...others] = writable(saved);
  if (only === undefined) return null;
  if (others.length === 0 && typeof saved[only] === "string") {
    return (
      <Entry
        {...rest}
        label={label}
        saved={saved[only]}
        value={isFields(rest.value) ? (rest.value[only] ?? null) : null}
        path={[...rest.path, only]}
      />
    );
  }
  return (
    <fieldset>
      <legend>{label}</legend>
      <FieldsOf saved={saved} {...rest} />
    </fieldset>
  );
}
