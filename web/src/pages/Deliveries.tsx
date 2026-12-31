import { Link } from "react-router";
import { type Connectors, HOMES, NAMES, useConnectors } from "../api/connectors";
import {
  type Delivery,
  type Webhook,
  useDeliveries,
  useRepeatDelivery,
  useWebhook,
} from "../api/webhook";
import { DeliveryState } from "../components/Delivery";
import { Outside } from "../components/sending/parts";
import { Loading, Notice, PageTitle, Problem } from "../components/ui";
import { useMay } from "../lib/may";
import { list, moment } from "../lib/text";

/** Where approved texts, posts and emails can go, and what became of each. */
export function DeliveriesPage() {
  const webhook = useWebhook();
  const connectors = useConnectors();
  const maySend = useMay("send");
  const failed = webhook.error ? webhook : connectors.error ? connectors : null;
  return (
    <>
      <PageTitle>Deliveries</PageTitle>
      {(webhook.isPending || connectors.isPending) && <Loading what="the settings" />}
      {failed && (
        <Problem
          title="The settings could not be loaded"
          error={failed.error}
          retry={() => void failed.refetch()}
        />
      )}
      {webhook.data?.problem && (
        <Notice kind="warning" title="Nothing is sent to the webhook">
          {webhook.data.problem}
        </Notice>
      )}
      {webhook.data && connectors.data && (
        <p className="lead">
          {[receiver(webhook.data, maySend), services(connectors.data, maySend)]
            .filter(Boolean)
            .join(" ") || (
            <>
              This server sends nothing to other programs. The{" "}
              <Link to="/settings#webhook">settings</Link> say how to connect one.
            </>
          )}
        </p>
      )}
      <Deliveries />
    </>
  );
}

function receiver({ host, on_approval }: Webhook, maySend: boolean): string {
  if (!host) return "";
  return on_approval
    ? `Every text goes to ${host} when it is approved.`
    : `Approved texts go to ${host} when ${maySend ? "you send" : "an approver sends"} them from their page.`;
}

function services({ buffer, brevo }: Connectors, maySend: boolean): string {
  const all = [buffer.connected && "posts to Buffer", brevo.connected && "emails to Brevo"].filter(
    (one) => one !== false,
  );
  if (all.length === 0) return "";
  const who = maySend ? "You" : "An approver";
  return `${who} can send approved ${list(all)} from the calendar and from their text.`;
}

function Deliveries() {
  const deliveries = useDeliveries();
  const repeat = useRepeatDelivery();
  if (deliveries.isPending) return <Loading what="the deliveries" />;
  const found = deliveries.data?.pages.flatMap((page) => page.items) ?? [];
  return (
    <>
      {deliveries.error && (
        <Problem
          title="The deliveries could not be loaded"
          error={deliveries.error}
          retry={() => void deliveries.refetch()}
        />
      )}
      {repeat.error && <Problem title="The text was not sent" error={repeat.error} />}
      {deliveries.data && found.length === 0 && <p>Nothing was sent yet.</p>}
      {found.length > 0 && (
        <table className="deliveries">
          <caption className="hidden">Deliveries, newest first</caption>
          <thead>
            <tr>
              <th scope="col">Text</th>
              <th scope="col">State</th>
              <th scope="col">Asked for</th>
              <th scope="col">
                <span className="hidden">Action</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {found.map((delivery) => (
              <Line
                key={delivery.id}
                delivery={delivery}
                busy={repeat.isPending}
                onRepeat={() => repeat.mutate(delivery.id)}
              />
            ))}
          </tbody>
        </table>
      )}
      {deliveries.hasNextPage && (
        <button
          type="button"
          disabled={deliveries.isFetchingNextPage}
          onClick={() => void deliveries.fetchNextPage()}
        >
          Show older deliveries
        </button>
      )}
    </>
  );
}

function Line({
  delivery,
  busy,
  onRepeat,
}: {
  delivery: Delivery;
  busy: boolean;
  onRepeat: () => void;
}) {
  const { campaign_id, content_id, campaign_name, version, created_at, destination } = delivery;
  const { part, target_name, sent_by } = delivery;
  const maySend = useMay("send");
  const what = destination === "buffer" ? "post" : "email";
  const name = part === null ? delivery.title : `${delivery.title}, ${what} ${part}`;
  const place = part === null ? "" : `#${what}s.${part - 1}`;
  return (
    <tr>
      <th scope="row">
        <Link to={`/campaigns/${campaign_id}/content/${content_id}?version=${version}${place}`}>
          {name}, version {version}
        </Link>
        <span className="sub">{campaign_name}</span>
        {target_name && <span className="sub">{target_name}</span>}
      </th>
      <td>
        <DeliveryState delivery={delivery} />
      </td>
      <td>
        {moment(created_at)}
        {sent_by && <span className="sub">{sent_by}</span>}
      </td>
      <td>
        {destination === "webhook"
          ? maySend &&
            delivery.status !== "waiting" && (
              <button type="button" disabled={busy} onClick={onRepeat}>
                Send again<span className="hidden">: {`${name}, version ${version}`}</span>
              </button>
            )
          : delivery.status === "unknown" && (
              <Outside to={HOMES[destination]}>{`Look in ${NAMES[destination]}`}</Outside>
            )}
      </td>
    </tr>
  );
}
