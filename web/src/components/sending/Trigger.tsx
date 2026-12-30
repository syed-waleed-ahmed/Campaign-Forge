import { Send } from "lucide-react";
import { NAMES, type Service } from "../../api/connectors";
import type { Delivery } from "../../api/webhook";
import { deliveryLabel } from "../Delivery";
import { State } from "../ui";

/** Opens the dialog for one post or email. Once it was sent, it says where it is. */
export function Trigger({
  service,
  name,
  delivery,
  news,
  onClick,
}: {
  service: Service;
  /** Such as "post 3". */
  name: string;
  delivery: Delivery | undefined;
  /** It was sent from this page: tell how it goes on. */
  news: boolean;
  onClick: () => void;
}) {
  const [label, mark] = delivery ? deliveryLabel(delivery) : [];
  return (
    <>
      <button type="button" className="quiet send" onClick={onClick}>
        {label && mark ? (
          <State mark={mark}>{label}</State>
        ) : (
          <>
            <Send />
            Send to {NAMES[service]}
          </>
        )}{" "}
        <span className="hidden">({name})</span>
      </button>
      {news && (
        <span className="hidden" role="status">
          {label && `${name}: ${label}`}
        </span>
      )}
    </>
  );
}
