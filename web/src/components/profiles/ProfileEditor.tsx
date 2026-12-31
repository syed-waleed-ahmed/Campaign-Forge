import { type QueryKey, useMutation, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, type SubmitEvent, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { ApiError, conflictWords, isConflict } from "../../api/client";
import { LeaveGuard } from "../LeaveGuard";
import { Confirm, Loading, Notice, PageTitle, Problem, focusProblem } from "../ui";
import { capital } from "../../lib/text";

/** What brands and audiences have in common: how one is loaded, saved and deleted. */
export interface ProfileType<Saved, Form> {
  /** "brand" or "audience". */
  word: string;
  /** The address of the list. */
  path: string;
  /** Where the list is kept. One profile is under this key and its id. */
  key: QueryKey;
  /** What looks different after a change. */
  shownIn: QueryKey[];
  name: (saved: Saved) => string;
  /** Another value after every change. */
  version: (saved: Saved) => string | number;
  form: (saved: Saved) => Form;
  /** Whether the server would take it. */
  fits: (form: Form) => boolean;
  one: (id: string) => Promise<Saved>;
  change: (saved: Saved, form: Form) => Promise<Saved>;
  remove: (id: string) => Promise<unknown>;
  /** What happens to the campaigns that use it. */
  onChange: (campaigns: number) => string;
  onDelete: (campaigns: number) => string;
}

interface Fields<Form> {
  form: Form;
  /** Someone tried to save: say what is wrong now. */
  checked: boolean;
  /** Nothing has been typed yet. */
  untouched: boolean;
  onChange: (part: Partial<Form>) => void;
}

/** The frame for a page of one profile, while it loads and when there is none. */
export function ProfilePage<Saved>({
  type,
  profile,
  children,
}: {
  type: Pick<ProfileType<Saved, unknown>, "word" | "path" | "name">;
  profile: { data: Saved | undefined; error: unknown; isPending: boolean; refetch: () => unknown };
  children: (saved: Saved) => ReactNode;
}) {
  const { word } = type;
  if (profile.isPending) return <Loading what={`the ${word}`} />;
  if (profile.data) {
    return (
      <>
        <PageTitle>{type.name(profile.data)}</PageTitle>
        {children(profile.data)}
      </>
    );
  }
  if (profile.error instanceof ApiError && profile.error.status === 404) {
    return (
      <>
        <PageTitle>{`${capital(word)} not found`}</PageTitle>
        <p>
          It may have been deleted. <Link to={type.path}>See your {word}s</Link>
        </p>
      </>
    );
  }
  return (
    <Problem
      title={`The ${word} could not be loaded`}
      error={profile.error}
      retry={() => void profile.refetch()}
    />
  );
}

/** A form that is saved with a button: other pages build on what is saved. */
export function ProfileEditor<
  Saved extends { id: string; campaigns: number },
  Form extends object,
>({
  type,
  saved,
  start: first,
  create,
  above,
  below,
  children,
}: {
  type: ProfileType<Saved, Form>;
  saved: Saved | null;
  start: Form;
  create: (form: Form) => Promise<Saved>;
  /** What can fill the form of a new one. */
  above?: (fields: Fields<Form>) => ReactNode;
  /** What else there is to decide about a saved one. */
  below?: (saved: Saved, fields: Fields<Form>) => ReactNode;
  children: (fields: Fields<Form>) => ReactNode;
}) {
  const { word } = type;
  const navigate = useNavigate();
  const client = useQueryClient();
  // What the form was filled with. A newer one on the server is a conflict, not an update.
  const [base, setBase] = useState(saved);
  const [start, setStart] = useState(first);
  const [form, setForm] = useState(first);
  const [checked, setChecked] = useState(false);
  const [attempts, setAttempts] = useState(0);
  const [newer, setNewer] = useState<Saved | null>(null);
  // What the server said about the newer one.
  const [refusal, setRefusal] = useState<string>();
  const [done, setDone] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const element = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (attempts > 0) focusProblem(element.current);
  }, [attempts]);
  // After the page knows that nothing is left to save, or it would ask before it leaves.
  useEffect(() => {
    if (done) void navigate(done, { replace: true });
  }, [done, navigate]);

  const changed = (id: string, now: Saved | null) => {
    if (now) client.setQueryData([...type.key, id], now);
    else client.removeQueries({ queryKey: [...type.key, id] });
    void client.invalidateQueries({ queryKey: type.key, exact: true });
    for (const queryKey of type.shownIn) void client.invalidateQueries({ queryKey });
  };
  const take = (now: Saved) => {
    const next = type.form(now);
    setBase(now);
    setStart(next);
    setForm(next);
    setNewer(null);
  };
  const save = useMutation({
    mutationFn: async (on: Saved | null) => (on ? type.change(on, form) : create(form)),
    onSuccess: (now) => {
      changed(now.id, now);
      take(now);
      if (!base) setDone(`${type.path}/${now.id}`);
    },
    onError: async (error) => {
      if (!base || !isConflict(error)) return;
      // Either someone changed it, or another one has the name.
      const current = await type.one(base.id).catch(() => null);
      if (current && type.version(current) !== type.version(base)) {
        setNewer(current);
        setRefusal(conflictWords(error));
      }
    },
  });
  const remove = useMutation({
    mutationFn: (on: Saved) => type.remove(on.id),
    onSuccess: (_, on) => {
      changed(on.id, null);
      setStart(form);
      setDone(type.path);
    },
    onSettled: () => setAsking(false),
  });

  const dirty = done === null && JSON.stringify(form) !== JSON.stringify(start);
  // Something beside the form changed what is saved. Without changes of its own, the form shows
  // that. With some, it keeps them, and saving them is a conflict.
  const [seen, setSeen] = useState(saved);
  if (saved !== seen) {
    setSeen(saved);
    if (saved && base && !dirty && type.version(saved) !== type.version(base)) take(saved);
  }
  const fields: Fields<Form> = {
    form,
    checked,
    untouched: !dirty,
    onChange: (part) => {
      save.reset();
      setForm({ ...form, ...part });
    },
  };
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    setChecked(true);
    if (type.fits(form)) save.mutate(base);
    else setAttempts(attempts + 1);
  };
  return (
    <>
      {!base && above?.(fields)}
      <form ref={element} className="brief panel" onSubmit={submit} noValidate>
        <LeaveGuard active={dirty}>{`Your changes to the ${word} are not saved.`}</LeaveGuard>
        {children(fields)}
        {newer ? (
          <Notice
            kind="error"
            title={`This ${word} was changed after you opened it`}
            actions={
              <>
                <button type="button" onClick={() => take(newer)}>
                  Use the saved one
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setBase(newer);
                    setNewer(null);
                    save.mutate(newer);
                  }}
                >
                  Save what is on this page
                </button>
              </>
            }
          >
            {refusal} Your changes are on this page only.
          </Notice>
        ) : (
          save.error && <Problem title={`The ${word} was not saved`} error={save.error} />
        )}
        {remove.error && <Problem title={`The ${word} was not deleted`} error={remove.error} />}
        {base && base.campaigns > 0 && <p className="hint">{type.onChange(base.campaigns)}</p>}
        <div className="actions">
          <button type="submit" className="primary" disabled={save.isPending}>
            {save.isPending ? "Saving..." : `Save the ${word}`}
          </button>
          {base && (
            <button type="button" onClick={() => setAsking(true)}>
              Delete...
            </button>
          )}
          <span className="hint" role="status">
            {save.isSuccess && !dirty && "Saved."}
          </span>
        </div>
        {asking && base && (
          <Confirm
            title={`Delete "${type.name(base)}"?`}
            confirm="Delete for good"
            cancel="Keep it"
            onCancel={() => setAsking(false)}
            onConfirm={() => remove.mutate(base)}
          >
            {base.campaigns > 0 ? type.onDelete(base.campaigns) : "No campaign uses it."} It cannot
            be undone.
          </Confirm>
        )}
      </form>
      {base && below?.(base, fields)}
    </>
  );
}
