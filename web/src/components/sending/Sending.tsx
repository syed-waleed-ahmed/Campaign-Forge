import { createContext, Fragment, type ReactNode, useContext, useMemo, useState } from "react";
import { Link } from "react-router";
import type { Campaign, ContentSummary } from "../../api/client";
import {
  type Connectors,
  NAMES,
  type PartRef,
  type Service,
  serviceFor,
  useConnectors,
  useSentParts,
} from "../../api/connectors";
import type { Delivery } from "../../api/webhook";
import { useMay } from "../../lib/may";
import { count, list } from "../../lib/text";
import { deliveryLabel } from "../Delivery";
import { Dialog } from "../Dialog";
import { State } from "../ui";
import { SendEmail } from "./SendEmail";
import { SendPost } from "./SendPost";
import { Trigger } from "./Trigger";
import "./sending.css";

interface Target extends PartRef {
  service: Service;
}

interface Context {
  campaign: string;
  connectors: Connectors | undefined;
  sent: Delivery[];
  /** The part that was sent last from this page, for who does not see its state change. */
  last: Target | null;
  open: (target: Target) => void;
  /** The text of the page, if its posts or emails can be sent as they stand there. */
  text: ContentSummary | null;
}

const Sent = createContext<Context | null>(null);

/**
 * What the posts and emails below it need to be sent to Buffer and Brevo. The dialog is up here,
 * because a post stands in the form of its text, and a form cannot be in another one.
 */
export function Sending({
  campaign,
  text = null,
  children,
}: {
  campaign: Campaign;
  text?: ContentSummary | null;
  children: ReactNode;
}) {
  const connectors = useConnectors().data;
  const connected = Boolean(connectors?.buffer.connected || connectors?.brevo.connected);
  const { data } = useSentParts(campaign.id, connected);
  const [target, open] = useState<Target | null>(null);
  const [last, setLast] = useState<Target | null>(null);
  const context = useMemo(
    () => ({ campaign: campaign.id, connectors, sent: data ?? [], last, open, text }),
    [campaign.id, connectors, data, last, text],
  );
  const close = () => open(null);
  const done = () => {
    setLast(target);
    close();
  };
  return (
    <Sent value={context}>
      {children}
      {target && (
        <Dialog
          title={
            target.service === "buffer"
              ? `Send post ${target.part} to Buffer`
              : `Send email ${target.part} to Brevo`
          }
          onClose={close}
        >
          {target.service === "buffer" ? (
            <SendPost target={target} onClose={close} onSent={done} />
          ) : (
            <SendEmail target={target} onClose={close} onSent={done} />
          )}
        </Dialog>
      )}
    </Sent>
  );
}

const PRESSING: Delivery["status"][] = ["unknown", "failed", "waiting", "delivered"];

/** The delivery that a person has to know about first. */
function first(deliveries: Delivery[]): Delivery | undefined {
  return [...deliveries].sort(
    (a, b) => PRESSING.indexOf(a.status) - PRESSING.indexOf(b.status),
  )[0];
}

/** Approved for the campaign as it is now. */
const isReady = (item: ContentSummary) => item.review === "approved" && !item.outdated;

/** Sends one post or email, or says where it is. Nothing as long as there is nothing to say. */
export function SendPart({
  campaign,
  item,
  part,
}: {
  campaign: string;
  item: ContentSummary;
  part: number;
}) {
  const context = useContext(Sent);
  const maySend = useMay("send");
  const service = serviceFor(item.kind);
  if (!context || !service) return null;
  const mine = context.sent.filter(
    (delivery) => delivery.content_id === item.id && delivery.part === part,
  );
  const current = first(mine.filter((delivery) => delivery.version === item.version));
  const { last } = context;
  if (!maySend || !context.connectors?.[service].connected || !isReady(item)) {
    const there = current ?? mine.find((delivery) => delivery.status !== "failed");
    if (!there) return null;
    const [label, mark] = deliveryLabel(there);
    return (
      <State mark={mark}>
        {label}
        {there.version !== item.version && `, version ${there.version}`}
      </State>
    );
  }
  return (
    <Trigger
      service={service}
      name={service === "buffer" ? `post ${part}` : `email ${part}`}
      delivery={current}
      news={last?.item === item.id && last.part === part}
      onClick={() =>
        context.open({ campaign, item: item.id, part, version: item.version, service })
      }
    />
  );
}

/** The same in the form of a text, for the item of a list. */
export function SendItem({ list, index }: { list: string; index: number }) {
  const context = useContext(Sent);
  if (!context?.text || (list !== "posts" && list !== "emails")) return null;
  return <SendPart campaign={context.campaign} item={context.text} part={index + 1} />;
}

/** How many posts or emails of the shown text are there, or what is missing before they can go. */
export function SendingState({ item }: { item: ContentSummary }) {
  const context = useContext(Sent);
  const maySend = useMay("send");
  const service = serviceFor(item.kind);
  if (!context || !service || !context.connectors?.[service].connected) return null;
  const name = NAMES[service];
  const what = service === "buffer" ? "post" : "email";
  const there = new Set(
    context.sent
      .filter(({ content_id, version, status }) => {
        return content_id === item.id && version === item.version && status === "delivered";
      })
      .map((delivery) => delivery.part),
  );
  const arrived =
    there.size > 0 &&
    `${count(there.size, what)} of version ${item.version} ${there.size === 1 ? "is" : "are"} there.`;
  return (
    <aside className="webhook" aria-labelledby="service">
      <h2 id="service">{name}</h2>
      {!maySend ? (
        <>
          {arrived && <p>{arrived}</p>}
          <p className="hint">{`An approver can send the ${what}s.`}</p>
        </>
      ) : isReady(item) ? (
        <p>{arrived || `Send each ${what} with the button beside its name.`}</p>
      ) : (
        <p className="hint">{`Approve version ${item.version} to send its ${what}s.`}</p>
      )}
    </aside>
  );
}

/** Why the posts or emails in the calendar have no button: their text has to be approved. */
export function NotReady({ campaign }: { campaign: Campaign }) {
  const context = useContext(Sent);
  const maySend = useMay("send");
  const texts = campaign.content.filter((item) => {
    const service = serviceFor(item.kind);
    return service && context?.connectors?.[service].connected && !isReady(item);
  });
  if (!maySend || texts.length === 0) return null;
  const services = texts.map((item) => serviceFor(item.kind)).filter((service) => service !== null);
  return (
    <p className="hint">
      {`Before you can send them to ${list(services.map((service) => NAMES[service]))}, approve `}
      {texts.map((item, index) => (
        <Fragment key={item.id}>
          {index > 0 && " and "}
          <Link to={`/campaigns/${campaign.id}/content/${item.id}`}>{item.title}</Link>
        </Fragment>
      ))}
      .
    </p>
  );
}
