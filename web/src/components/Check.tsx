import { type ReactNode, useEffect, useId, useRef } from "react";
import { count } from "../lib/text";

/** What a file or a service says, before anything is saved. It takes the focus when it comes. */
export function Check({
  name,
  rows,
  known,
  saving,
  onSave,
  onCancel,
  children,
}: {
  name: string;
  rows: number;
  /** Whether the same numbers are here already. */
  known: boolean;
  saving: boolean;
  onSave: () => void;
  onCancel: () => void;
  children: ReactNode;
}) {
  const id = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  const useful = rows > 0 && !known;
  return (
    <section className="check" aria-labelledby={id}>
      <h3 id={id} ref={heading} tabIndex={-1}>
        Check {name}
      </h3>
      {children}
      <div className="actions">
        {useful && (
          <button type="button" className="primary" disabled={saving} onClick={onSave}>
            Save {count(rows, "row")}
          </button>
        )}
        <button type="button" onClick={onCancel}>
          {useful ? "Do not save" : "Close"}
        </button>
      </div>
    </section>
  );
}
