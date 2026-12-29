import { Link } from "react-router";
import { type TextRef, useDeliveries, useRepeatDelivery, useSendText, useWebhook } from "../api/webhook";
import { DeliveryState } from "./Delivery";
import { Problem } from "./ui";

/** Sends the shown version of a text to the webhook of this server. Without one: nothing. */
export function SendToWebhook({
  campaign,
  item,
  version,
  approved,
}: TextRef & { version: number; approved: boolean }) {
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
      {!approved && <p className="hint">Approve version {version} to send it.</p>}
      {approved && last?.status !== "waiting" && (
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
