import { ExternalLink } from "lucide-react";
import type { ReactNode } from "react";
import { HOMES, NAMES, type Service } from "../../api/connectors";
import type { Delivery } from "../../api/webhook";
import { moment } from "../../lib/text";
import { Notice } from "../ui";

/** A page of another website, in a new tab. */
export function Outside({
  to,
  button = false,
  children,
}: {
  to: string;
  button?: boolean;
  children: ReactNode;
}) {
  return (
    <a href={to} target="_blank" rel="noreferrer" className={button ? "button" : "outside-link"}>
      {children}
      <ExternalLink />
      <span className="hidden"> (opens in a new tab)</span>
    </a>
  );
}

export function WithClose({ onClose, children }: { onClose: () => void; children: ReactNode }) {
  return (
    <div className="sending">
      {children}
      <div className="actions">
        <button type="button" onClick={onClose}>
          Close
        </button>
      </div>
    </div>
  );
}

/** What there is to know about it. */
export function Reasons({ notes }: { notes: string[] }) {
  if (notes.length === 0) return null;
  return (
    <Notice kind="warning">
      {notes.map((note) => (
        <p key={note}>{note}</p>
      ))}
    </Notice>
  );
}

/** Whom to ask about it, in a team. */
const by = ({ sent_by }: Delivery) => sent_by && `${sent_by} sent it. `;

/** What became of the same version before: a second one is easily made and hard to notice. */
export function Before({
  past: { there, failure },
  what,
  service,
}: {
  past: { there: Delivery | null; failure: string };
  what: "post" | "email";
  service: Service;
}) {
  const name = NAMES[service];
  const look = there && (
    <Outside to={there.remote_url ?? HOMES[service]}>{`Look in ${name}`}</Outside>
  );
  return (
    <>
      {there?.status === "waiting" && (
        <Notice title={there.error ? `This ${what} waits` : `This ${what} is on its way to ${name}`}>
          {by(there)}
          {there.error}
          {there.error && there.next_attempt_at && (
            <p>Next attempt: {moment(there.next_attempt_at)}</p>
          )}
        </Notice>
      )}
      {there?.status === "delivered" && (
        <Notice title={`This ${what} is in ${name} already`} actions={look}>
          {by(there)}
          {there.mode === "scheduled" && there.due_at
            ? `It was scheduled for ${moment(there.due_at)}. `
            : "It went there as a draft. "}
          If you send it again, {name} has it twice.
        </Notice>
      )}
      {there?.status === "unknown" && (
        <Notice kind="warning" title={`Nobody knows if this ${what} arrived`} actions={look}>
          {by(there)}
          {there.error} Send it again only if it is not there.
        </Notice>
      )}
      {failure && (
        <Notice kind="error" title="The last try did not work">
          {failure}
        </Notice>
      )}
    </>
  );
}
