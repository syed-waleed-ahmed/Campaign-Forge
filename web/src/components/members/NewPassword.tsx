import { useState } from "react";
import { Field } from "../ui";

/** A field for a new password, which can be shown while it is typed. */
export function NewPassword({
  label,
  hint,
  value,
  onText,
  error,
}: {
  label: string;
  hint?: string;
  value: string;
  onText: (value: string) => void;
  error?: string | undefined;
}) {
  const [shown, setShown] = useState(false);
  return (
    <div>
      <Field
        label={label}
        hint={hint}
        type={shown ? "text" : "password"}
        autoComplete="new-password"
        // Neither is wanted while the password can be read.
        spellCheck={false}
        autoCapitalize="none"
        value={value}
        onText={onText}
        error={error}
        required
      />
      <label className="choice">
        <input
          type="checkbox"
          checked={shown}
          onChange={(event) => setShown(event.target.checked)}
        />
        Show the password
      </label>
    </div>
  );
}
