import {
  ArrowLeft,
  Circle,
  CircleCheck,
  CircleDashed,
  CircleDot,
  CircleMinus,
  CirclePause,
  CircleX,
  type LucideIcon,
  TriangleAlert,
} from "lucide-react";
import {
  type ComponentProps,
  type ReactNode,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
} from "react";
import { Link } from "react-router";
import { ApiError } from "../api/client";
import { type Room, measured, overLimit } from "../lib/limits";
import { type Mark, ago, moment } from "../lib/text";

/** Each has a shape of its own: the colour is never the only sign. */
const MARKS: Record<Mark, LucideIcon> = {
  draft: CircleDashed,
  open: Circle,
  active: CircleDot,
  waiting: CirclePause,
  warning: TriangleAlert,
  done: CircleCheck,
  failed: CircleX,
  skipped: CircleMinus,
};

/** A state as a sign and a word. */
export function State({ mark, children }: { mark: Mark; children: ReactNode }) {
  const Icon = MARKS[mark];
  return (
    <span className="state">
      <Icon className={`mark mark-${mark}`} />
      {children}
    </span>
  );
}

/** When something was, as people say it. The exact time is in the title and for screen readers. */
export function When({ at }: { at: string }) {
  const exact = moment(at);
  return (
    <time dateTime={at} title={exact}>
      <span aria-hidden="true">{ago(at)}</span>
      <span className="hidden">{exact}</span>
    </time>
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

/** The way back to the list that a page belongs to, in front of its title. */
export function Back({ to, children }: { to: string; children: string }) {
  return (
    <Link className="button quiet icon back" to={to} title={children}>
      <ArrowLeft />
      <span className="hidden">{children}</span>
    </Link>
  );
}

interface FrameProps {
  id: string;
  label: ReactNode;
  /** The label is for people who do not see that the field belongs to a list. */
  labelHidden?: boolean | undefined;
  hint?: ReactNode;
  error?: string | undefined;
  /** How long the text is and may be. */
  count?: ReactNode;
  /** What to check in it. */
  notes?: ReactNode;
  className?: string | undefined;
  /** The control. It gets what connects it with the texts around it. */
  children: (shared: {
    id: string;
    "aria-describedby": string | undefined;
    "aria-invalid": true | undefined;
  }) => ReactNode;
}

/** A control with its label above it, and what is to say about it below. */
export function FieldFrame({
  id,
  label,
  labelHidden,
  hint,
  error,
  count,
  notes,
  className,
  children,
}: FrameProps) {
  const described = [
    hint && `${id}-hint`,
    error && `${id}-error`,
    notes && `${id}-notes`,
    count && `${id}-count`,
  ];
  return (
    <div className={className ? `field ${className}` : "field"}>
      <label htmlFor={id} className={labelHidden ? "hidden" : undefined}>
        {label}
      </label>
      {hint && (
        <p className="hint" id={`${id}-hint`}>
          {hint}
        </p>
      )}
      {children({
        id,
        "aria-describedby": described.filter(Boolean).join(" ") || undefined,
        "aria-invalid": error ? true : undefined,
      })}
      <div className="under">
        {(error || notes) && (
          <div>
            {error && (
              <p className="error" id={`${id}-error`}>
                {error}
              </p>
            )}
            {notes && <div id={`${id}-notes`}>{notes}</div>}
          </div>
        )}
        {count && (
          <p className="count" id={`${id}-count`}>
            {count}
          </p>
        )}
      </div>
    </div>
  );
}

type FieldProps = {
  label: string;
  hint?: ReactNode;
  error?: string | undefined;
  value: string;
  onText: (value: string) => void;
  /** The server refuses a longer text. */
  max?: number;
  rows?: number;
} & Omit<ComponentProps<"input">, "value" | "onChange" | "max" | "ref">;

/** A labelled text field that says what is wrong with it and how much room is left. */
export function Field({ label, hint, error, value, onText, max, rows, ...input }: FieldProps) {
  const id = useId();
  const room = { max: max ?? null, recommended: null, per: "text", depends: false } as const;
  return (
    <FieldFrame
      id={id}
      label={label}
      hint={hint}
      error={error ?? overLimit(value, room)}
      count={counter(value, room)}
    >
      {(shared) =>
        rows ? (
          <textarea
            {...shared}
            value={value}
            rows={rows}
            required={input.required}
            onChange={(event) => onText(event.target.value)}
          />
        ) : (
          <input
            type="text"
            {...input}
            {...shared}
            value={value}
            onChange={(event) => onText(event.target.value)}
          />
        )
      }
    </FieldFrame>
  );
}

/** Takes the user to the first field that needs a change. */
export function focusProblem(form: HTMLElement | null): void {
  const problem = form?.querySelector<HTMLElement>("[aria-invalid=true]");
  // Of a group, its first control.
  (problem?.querySelector("input") ?? problem)?.focus();
}

/**
 * How long a text is and how much fits. Nothing while the limit is far away, unless the length
 * decides how the text looks where it is read.
 */
export function counter(
  text: string,
  room: Room,
  { always = false, folds = false } = {},
): ReactNode {
  const { max, recommended } = room;
  const length = measured(text, room);
  if (max !== null && length > max) return null; // the error says it
  if (recommended !== null) {
    if (folds) {
      return length > recommended
        ? `${length}, and the first ${recommended} show before "more"`
        : `${length} of the ${recommended} that show before "more"`;
    }
    return length > recommended ? (
      <span className="caution">
        {length}, longer than the {recommended} recommended
      </span>
    ) : (
      `${length} of ${recommended} recommended`
    );
  }
  if (max === null || !(always || room.depends || length > max * 0.8)) return null;
  return `${room.per === "paragraph" ? "Longest post: " : ""}${length} of ${max}`;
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
  // As in Dialog: closed while it is still in the page, it puts the focus back to where it was.
  useLayoutEffect(() => {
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
