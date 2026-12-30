import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/client";
import { membersApi } from "../../api/members";
import { keys } from "../../api/queries";
import { Field, Problem, focusProblem } from "../ui";
import { NewPassword } from "./NewPassword";

/** A member changes the own password, and is signed out in every other browser. */
export function OwnPassword() {
  const client = useQueryClient();
  const form = useRef<HTMLFormElement>(null);
  const [current, setCurrent] = useState("");
  const [password, setPassword] = useState("");
  const change = useMutation({
    mutationFn: () => membersApi.changePassword({ current, new: password }),
    onSuccess: (session) => {
      setCurrent("");
      setPassword("");
      client.setQueryData(keys.session, session);
      return client.invalidateQueries({ queryKey: ["sessions"] });
    },
  });
  const { error } = change;
  const about = (type: string) =>
    error instanceof ApiError && error.type === type ? error.message : undefined;
  const wrong = about("wrong_password");
  const weak = about("weak_password");
  useEffect(() => {
    if (wrong ?? weak) focusProblem(form.current);
  }, [wrong, weak, change.submittedAt]);
  return (
    <form
      ref={form}
      className="own-password"
      onSubmit={(event: SubmitEvent) => {
        event.preventDefault();
        change.mutate();
      }}
    >
      <Field
        label="Current password"
        type="password"
        autoComplete="current-password"
        value={current}
        onText={setCurrent}
        error={wrong}
        required
      />
      <NewPassword
        label="New password"
        hint="Four or five words are easy to remember and hard to guess."
        value={password}
        onText={setPassword}
        error={weak}
      />
      {error && !wrong && !weak && <Problem title="The password was not changed" error={error} />}
      <button type="submit" disabled={change.isPending}>
        Change the password
      </button>
      <p className="hint" role="status">
        {change.isSuccess
          ? "Your password is changed. Every other browser is signed out."
          : "Every other browser where you are signed in is signed out."}
      </p>
    </form>
  );
}
