import { Link } from "react-router";
import { type TextRef, useDeliveries, useRepeatDelivery, useSendText, useWebhook } from "../api/webhook";
import { DeliveryState } from "./Delivery";
import { Problem } from "./ui";

interface Shown {
  version: number;
  approved: boolean;
  /** The brief has changed since the version was written or approved. */
  outdated: boolean;
  newest: boolean;
}

/** Sends the shown version of a text to the webhook of this server. Without one: nothing. */
export function SendToWebhook({ campaign, item, ...shown }: TextRef & Shown) {
  const { version } = shown;
  const ready = shown.approved && !shown.outdated;
  const text = { campaign, item };
  const webhook = useWebhook();
  const host = webhook.data?.host;
  const deliveries = useDeliveries(text, Boolean(host));
  const send = useSendText(text);
  const repeat = useRepeatDelivery();
  if (!host) return null;

  const last = deliveries.data?.pages
    .flatMap((page) => page.items)
    .find((delivery) => delivery.version === version);
  const failed = send.error ?? repeat.error;
  const busy = send.isPending || repeat.isPending;
  return (
    <aside className="webhook" aria-labelledby="webhook">
      <h2 id="webhook">Webhook</h2>
      <p className="sub">Approved texts go to {host}.</p>
      <div role="status">{last && <DeliveryState delivery={last} />}</div>
      {!ready && <p className="hint">{missing(shown)}</p>}
      {ready && last?.status !== "waiting" && (
        <button
          type="button"
          disabled={busy || deliveries.isPending}
          onClick={() => (last ? repeat.mutate(last.id) : send.mutate(version))}
        >
          {last ? `Send version ${version} again` : `Send version ${version}`}
        </button>
      )}
      {failed && <Problem title="The text was not sent" error={failed} />}
      <Link to="/webhook">All deliveries</Link>
    </aside>
  );
}

/** Why this version cannot be sent, and what to do about it. It may have been sent before. */
function missing({ version, approved, newest }: Shown): string {
  if (!newest) return `Version ${version} cannot be sent: only the newest version can be approved.`;
  if (!approved) return `Approve version ${version} to send it.`;
  return (
    `Version ${version} cannot be sent now. It was approved before the brief changed, so it can ` +
    `still have an old price. If it is right, "Approve version ${version}" approves it for the ` +
    "new brief. Then it can be sent."
  );
}
