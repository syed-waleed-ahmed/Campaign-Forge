import "./Delivery.css";
import { NAMES } from "../api/connectors";
import { type Delivery, isSending } from "../api/webhook";
import { type Mark, moment } from "../lib/text";
import { State } from "./ui";

const STATES: Record<Delivery["status"], [label: string, mark: Mark]> = {
  waiting: ["Waiting", "waiting"],
  delivered: ["Delivered", "done"],
  failed: ["Not delivered", "failed"],
  unknown: ["Unknown", "warning"],
};

/** What became of a delivery, and for a post or an email also where it is. */
export function deliveryLabel(delivery: Delivery): [label: string, mark: Mark] {
  const { status, destination, mode } = delivery;
  const [label, mark] = STATES[status];
  if (destination === "webhook") return [isSending(delivery) ? "Sending" : label, mark];
  const name = NAMES[destination];
  switch (status) {
    case "waiting":
      return [isSending(delivery) ? `Sending to ${name}` : `Waiting for ${name}`, mark];
    case "delivered":
      return [mode === "scheduled" ? `Scheduled in ${name}` : `Draft in ${name}`, mark];
    case "failed":
      return [`Not sent to ${name}`, mark];
    case "unknown":
      return [`Unknown, look in ${name}`, mark];
  }
}

/** Whether something has arrived, and if not, why and what happens next. */
export function DeliveryState({ delivery }: { delivery: Delivery }) {
  const [label, mark] = deliveryLabel(delivery);
  const { status, error, due_at, last_attempt_at, next_attempt_at } = delivery;
  return (
    <>
      <State mark={mark}>{label}</State>
      {status === "delivered" && due_at && (
        <span className="sub">To be published {moment(due_at)}</span>
      )}
      {status === "delivered" && !due_at && last_attempt_at && (
        <span className="sub">{moment(last_attempt_at)}</span>
      )}
      {error && <span className="sub">{error}</span>}
      {status === "waiting" && error && next_attempt_at && (
        <span className="sub">Next attempt: {moment(next_attempt_at)}</span>
      )}
    </>
  );
}
