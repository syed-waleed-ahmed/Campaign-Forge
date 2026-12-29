import { type ComponentProps, type ReactNode, useEffect, useId, useRef } from "react";
import { ApiError } from "../api/client";
import { type Mark, count } from "../lib/text";

/** A small drawn state with its name. The drawing is never the only sign. */
export function State({ mark, children }: { mark: Mark; children: ReactNode }) {
  return (
    <span className="state">
      <span className={`mark mark-${mark}`} aria-hidden="true" />
      {children}
    </span>
  );
}

export function Tag({ kind, children }: { kind?: "warning"; children: ReactNode }) {
  return <span className={kind ? `tag tag-${kind}` : "tag"}>{children}</span>;
}

export function Notice({
  kind = "info",
  title,
  children,
  actions,
}: {
  kind?: "info" | "warning" | "error";
  title?: string;
  children?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className={`notice notice-${kind}`} role={kind === "error" ? "alert" : "status"}>
      {title && <strong>{title}</strong>}
      {children && <div>{children}</div>}
      {actions && <div className="actions">{actions}</div>}
    </div>
  );
}

/** What went wrong, in the server's words, with a way to try again. */
export function Problem({
  title,
  error,
  retry,
}: {
  title: string;
  error: unknown;
  retry?: () => void;
}) {
  const details = error instanceof ApiError ? error.details : [];
  return (
    <Notice
      kind="error"
      title={title}
      actions={
        retry && (
          <button type="button" onClick={retry}>
            Try again
          </button>
        )
      }
    >
      {error instanceof Error ? error.message : String(error)}
      {details.length > 0 && (
        <ul>
          {details.map((detail) => (
            <li key={detail}>{detail}</li>
          ))}
        </ul>
      )}
      {error instanceof ApiError && error.status >= 500 && error.requestId && (
        <p className="sub">Request {error.requestId}: the log of the server says more.</p>
      )}
    </Notice>
  );
}

export function Loading({ what }: { what: string }) {
  return (
    <p className="loading" role="status">
      Loading {what}...
    </p>
  );
}

export function PageTitle({ children }: { children: string }) {
  useEffect(() => {
    document.title = `${children} - Campaign Forge`;
  }, [children]);
  return <h1>{children}</h1>;
}

type FieldProps = {
  label: string;
  hint?: ReactNode;
  error?: string | undefined;
  value: string;
  onText: (value: string) => void;
  /** The server refuses a longer text. */
  max?: number | undefined;
  /** Longer texts are allowed, but cut off where people read them. */
  recommended?: number | null | undefined;
  rows?: number;
} & Omit<ComponentProps<"input">, "value" | "onChange" | "max" | "ref">;

/** A labelled text field that says what is wrong with it and how much room is left. */
export function Field({
  label,
  hint,
  error,
  value,
  onText,
  max,
  recommended,
  rows,
  ...input
}: FieldProps) {
  const id = useId();
  const problem = error ?? overLimit(value, max);
  // A limit is worth reading when it is near, a recommended length always.
  const counted = max && (recommended != null || value.length > max * 0.8) ? max : undefined;
  const described = [hint && `${id}-hint`, counted && `${id}-count`, problem && `${id}-error`]
    .filter(Boolean)
    .join(" ");
  const shared = {
    id,
    value,
    "aria-describedby": described || undefined,
    "aria-invalid": problem ? true : undefined,
  };
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {hint && (
        <p className="hint" id={`${id}-hint`}>
          {hint}
        </p>
      )}
      {rows ? (
        <textarea
          {...shared}
          rows={rows}
          required={input.required}
          onChange={(event) => onText(event.target.value)}
        />
      ) : (
        <input type="text" {...input} {...shared} onChange={(event) => onText(event.target.value)} />
      )}
      {(problem ?? counted) && (
        <div className="under">
          {problem && (
            <p className="error" id={`${id}-error`}>
              {problem}
            </p>
          )}
          {counted && (
            <p className="count" id={`${id}-count`}>
              {counter(value.length, counted, recommended ?? null)}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

/** Takes the user to the first field that needs a change. */
export function focusProblem(form: HTMLElement | null): void {
  const problem = form?.querySelector<HTMLElement>("[aria-invalid=true]");
  // Of a group, its first control.
  (problem?.querySelector("input") ?? problem)?.focus();
}

export function overLimit(value: string, max: number | undefined): string | undefined {
  return max && value.length > max
    ? `${count(value.length - max, "character")} over the limit of ${max}`
    : undefined;
}

function counter(length: number, max: number, recommended: number | null): ReactNode {
  if (recommended === null || length > max) return `${length} of ${max}`;
  return length > recommended ? (
    <span className="caution">
      {length}, longer than the {recommended} recommended
    </span>
  ) : (
    `${length} of ${recommended} recommended`
  );
}

/** Asks before something is lost. Escape is the same as "stay". */
export function Confirm({
  title,
  children,
  confirm,
  cancel,
  onConfirm,
  onCancel,
}: {
  title: string;
  children: ReactNode;
  confirm: string;
  cancel: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      aria-labelledby={id}
      onCancel={(event) => {
        event.preventDefault();
        onCancel();
      }}
    >
      <h2 id={id}>{title}</h2>
      <p>{children}</p>
      <div className="actions">
        <button type="button" className="primary" onClick={onCancel}>
          {cancel}
        </button>
        <button type="button" onClick={onConfirm}>
          {confirm}
        </button>
      </div>
    </dialog>
  );
}
