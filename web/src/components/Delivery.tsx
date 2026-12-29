import "./Delivery.css";
import { type Delivery, isSending } from "../api/webhook";
import { type Mark, moment } from "../lib/text";
import { State } from "./ui";

const STATES: Record<Delivery["status"], [label: string, mark: Mark]> = {
  waiting: ["Waiting", "waiting"],
  delivered: ["Delivered", "done"],
  failed: ["Not delivered", "failed"],
};

/** Whether a text has arrived, and if not, why and what happens next. */
export function DeliveryState({ delivery }: { delivery: Delivery }) {
  const [label, mark] = STATES[delivery.status];
  const { status, error, last_attempt_at, next_attempt_at } = delivery;
  return (
    <>
      <State mark={mark}>{isSending(delivery) ? "Sending" : label}</State>
      {status === "delivered" && last_attempt_at && (
        <span className="sub">{moment(last_attempt_at)}</span>
      )}
      {error && <span className="sub">{error}</span>}
      {status === "waiting" && error && next_attempt_at && (
        <span className="sub">Next attempt: {moment(next_attempt_at)}</span>
      )}
    </>
  );
}
