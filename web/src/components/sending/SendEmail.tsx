import { useId, useState } from "react";
import {
  type EmailOffer,
  HOMES,
  type PartRef,
  useEmailOffer,
  useSendPart,
} from "../../api/connectors";
import { FieldFrame, Loading, Notice, Problem } from "../ui";
import { Before, Outside, Reasons, WithClose } from "./parts";

interface Props {
  target: PartRef;
  onClose: () => void;
  onSent: () => void;
}

/** An email as Brevo will have it. It is always a draft: who gets it is decided there. */
export function SendEmail({ target, onClose, onSent }: Props) {
  const offer = useEmailOffer(target);
  if (offer.isPending) {
    return (
      <WithClose onClose={onClose}>
        <Loading what="your senders from Brevo" />
      </WithClose>
    );
  }
  if (!offer.data) {
    return (
      <WithClose onClose={onClose}>
        <Problem
          title="The senders could not be loaded"
          error={offer.error}
          retry={() => void offer.refetch()}
        />
      </WithClose>
    );
  }
  if (offer.data.senders.length === 0) {
    return (
      <WithClose onClose={onClose}>
        <Notice
          title="Your Brevo account has no confirmed sender yet"
          actions={
            <>
              <Outside to={HOMES.brevo} button>
                Open Brevo
              </Outside>
              <button type="button" onClick={() => void offer.refetch()}>
                {offer.isFetching ? "Looking..." : "Look again"}
              </button>
            </>
          }
        >
          A sender is the address that your readers see. Add one in Brevo and confirm it, and it
          appears here.
        </Notice>
      </WithClose>
    );
  }
  return <EmailForm offer={offer.data} target={target} onClose={onClose} onSent={onSent} />;
}

function EmailForm({ offer, target, onClose, onSent }: Props & { offer: EmailOffer }) {
  const send = useSendPart(target, "brevo");
  const [chosen, choose] = useState(() => offer.senders[0]?.id ?? 0);
  const { there } = offer;
  const onItsWay = there?.status === "waiting";
  return (
    <form
      className="sending"
      onSubmit={(event) => {
        event.preventDefault();
        if (onItsWay || send.isPending) return;
        send.mutate(
          { sender_id: chosen, ...(there ? { after: there.id } : {}) },
          { onSuccess: onSent },
        );
      }}
    >
      <Before past={offer} what="email" service="brevo" />
      {!onItsWay && (
        <>
          <p>
            Brevo gets a draft of an email campaign. You choose there who receives it, and you send
            it there. This app puts no unsubscribe link in it, so check that it has one.
          </p>
          <Sender offer={offer} chosen={chosen} onChoose={choose} />
          <Reasons notes={offer.notes} />
          <section className="goes" aria-label="The email that Brevo gets">
            <dl>
              <dt>Subject</dt>
              <dd>{offer.subject}</dd>
              {offer.preview_text && (
                <>
                  <dt>Preview text</dt>
                  <dd>{offer.preview_text}</dd>
                </>
              )}
            </dl>
            {/* The server renders Markdown and lets no markup of the text through. */}
            <div className="text email" dangerouslySetInnerHTML={{ __html: offer.html }} />
            {!offer.link && (
              <p className="hint">Without a link, because the campaign has no landing page.</p>
            )}
          </section>
        </>
      )}
      {send.error && <Problem title="The email was not sent" error={send.error} />}
      <div className="actions">
        {!onItsWay && (
          <button type="submit" className="primary" disabled={send.isPending}>
            {there ? "Send a second draft to Brevo" : "Send draft to Brevo"}
          </button>
        )}
        <button type="button" onClick={onClose}>
          {onItsWay ? "Close" : "Cancel"}
        </button>
      </div>
    </form>
  );
}

function Sender({
  offer,
  chosen,
  onChoose,
}: {
  offer: EmailOffer;
  chosen: number;
  onChoose: (id: number) => void;
}) {
  const id = useId();
  return (
    <FieldFrame id={id} label="From">
      {(shared) => (
        <select
          {...shared}
          value={chosen}
          onChange={(event) => onChoose(Number(event.target.value))}
        >
          {offer.senders.map(({ id, name, email }) => (
            <option key={id} value={id}>
              {name ? `${name} <${email}>` : email}
            </option>
          ))}
        </select>
      )}
    </FieldFrame>
  );
}
