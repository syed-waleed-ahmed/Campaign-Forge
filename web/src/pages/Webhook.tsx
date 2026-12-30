import { Link } from "react-router";
import { type Delivery, useDeliveries, useRepeatDelivery, useWebhook } from "../api/webhook";
import { DeliveryState } from "../components/Delivery";
import { Loading, Notice, PageTitle, Problem } from "../components/ui";
import { useMay } from "../lib/may";
import { moment } from "../lib/text";

/** Where approved texts are sent, and what became of each. */
export function WebhookPage() {
  const webhook = useWebhook();
  return (
    <>
      <PageTitle>Webhook</PageTitle>
      {webhook.isPending && <Loading what="the settings" />}
      {webhook.error && (
        <Problem
          title="The settings could not be loaded"
          error={webhook.error}
          retry={() => void webhook.refetch()}
        />
      )}
      {webhook.data?.problem && (
        <Notice kind="warning" title="Nothing is sent">
          {webhook.data.problem}
        </Notice>
      )}
      {webhook.data && !webhook.data.problem && (
        <p className="lead">
          {!webhook.data.host
            ? "This server sends texts nowhere. To hand approved texts to another program, set CF_WEBHOOK_URL on the server and start it again."
            : webhook.data.on_approval
              ? `Every text goes to ${webhook.data.host} when it is approved.`
              : `Approved texts go to ${webhook.data.host} when you send them from their page.`}
        </p>
      )}
      <Deliveries />
    </>
  );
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
  const { campaign_id, content_id, campaign_name, title, version, created_at } = delivery;
  const maySend = useMay("send");
  return (
    <tr>
      <th scope="row">
        <Link to={`/campaigns/${campaign_id}/content/${content_id}?version=${version}`}>
          {title}, version {version}
        </Link>
        <span className="sub">{campaign_name}</span>
      </th>
      <td>
        <DeliveryState delivery={delivery} />
      </td>
      <td>
        {moment(created_at)}
        {delivery.sent_by && <span className="sub">{delivery.sent_by}</span>}
      </td>
      <td>
        {maySend && delivery.status !== "waiting" && (
          <button type="button" disabled={busy} onClick={onRepeat}>
            Send again<span className="hidden">: {`${title}, version ${version}`}</span>
          </button>
        )}
      </td>
    </tr>
  );
}
