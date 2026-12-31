import { useState } from "react";
import { useSignInOptions } from "../../api/members";
import { Field } from "../ui";

/** A field for a new password, which can be shown while it is typed. */
export function NewPassword({
  value,
  onText,
  error,
}: {
  value: string;
  onText: (value: string) => void;
  error?: string | undefined;
}) {
  const [shown, setShown] = useState(false);
  const least = useSignInOptions().data?.min_password;
  return (
    <div>
      <Field
        label="New password"
        hint={`${least ? `At least ${least} characters. ` : ""}Four or five words are easy to remember.`}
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
