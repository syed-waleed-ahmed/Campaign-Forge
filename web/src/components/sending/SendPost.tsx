import { useId, useState } from "react";
import {
  type Channel,
  HOMES,
  type PartRef,
  type PostOffer,
  usePostOffer,
  useSendPart,
} from "../../api/connectors";
import { weekdayText } from "../../lib/metrics";
import { count, moment } from "../../lib/text";
import { clockIn, firstTime, instantOf, knownZone } from "../../lib/zones";
import { FieldFrame, Loading, Notice, Problem } from "../ui";
import { Before, Outside, Reasons, WithClose } from "./parts";

interface Props {
  target: PartRef;
  onClose: () => void;
  onSent: () => void;
}

/** Everything that a person decides about a post before Buffer gets it. */
export function SendPost({ target, onClose, onSent }: Props) {
  const offer = usePostOffer(target);
  if (offer.isPending) {
    return (
      <WithClose onClose={onClose}>
        <Loading what="your channels from Buffer" />
      </WithClose>
    );
  }
  if (!offer.data) {
    return (
      <WithClose onClose={onClose}>
        <Problem
          title="The channels could not be loaded"
          error={offer.error}
          retry={() => void offer.refetch()}
        />
      </WithClose>
    );
  }
  if (offer.data.channels.length === 0) {
    return (
      <WithClose onClose={onClose}>
        <Notice
          title="Your Buffer account has no channel yet"
          actions={
            <>
              <Outside to={HOMES.buffer} button>
                Open Buffer
              </Outside>
              <button type="button" onClick={() => void offer.refetch()}>
                {offer.isFetching ? "Looking..." : "Look again"}
              </button>
            </>
          }
        >
          A channel is an account at a network, such as a page on LinkedIn. Connect one in Buffer,
          and it appears here.
        </Notice>
      </WithClose>
    );
  }
  return <PostForm offer={offer.data} target={target} onClose={onClose} onSent={onSent} />;
}

/** Buffer needs a moment to get it. */
const isPast = (due: Date, now: Date) => due.getTime() < now.getTime() + 60_000;

function PostForm({ offer, target, onClose, onSent }: Props & { offer: PostOffer }) {
  const send = useSendPart(target, "buffer");
  const [chosen, choose] = useState(
    () => offer.channels.find((channel) => channel.fits && !channel.problem)?.id ?? "",
  );
  const [planned, plan] = useState(false);
  const [time, setTime] = useState<string | null>(null);
  const [now, setNow] = useState(() => new Date());
  const channel = offer.channels.find(({ id }) => id === chosen);
  const zone = knownZone(channel?.timezone ?? null);
  const start = offer.date === null ? null : firstTime(offer.date, zone, now);
  const reasons = [
    ...(channel?.only_draft ?? []),
    ...(start === null && offer.date !== null && channel?.only_draft.length === 0
      ? ["Its day is over in the time zone of the channel."]
      : []),
  ];
  const at = time ?? start ?? "";
  const due =
    planned && reasons.length === 0 && offer.date !== null && at
      ? instantOf(offer.date, at, zone)
      : null;
  const past = due !== null && isPast(due, now);
  // On a day on which the clocks change, the clock of the channel can skip the time.
  const clock = due === null ? null : clockIn(zone, due);
  const otherDay = clock !== null && clock.date !== offer.date;
  const there = channel?.there ?? null;
  const onItsWay = there?.status === "waiting";
  const scheduling = planned && reasons.length === 0;

  const submit = () => {
    if (!channel || channel.problem || onItsWay || send.isPending) return;
    // The dialog may have been open for a while.
    const sent = new Date();
    if (scheduling && (due === null || otherDay || isPast(due, sent))) {
      setTime(at);
      setNow(sent);
      return;
    }
    send.mutate(
      {
        channel_id: channel.id,
        ...(due ? { due_at: due.toISOString() } : {}),
        ...(there ? { after: there.id } : {}),
      },
      { onSuccess: onSent },
    );
  };
  return (
    <form
      className="sending"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <ChannelField offer={offer} chosen={chosen} onChoose={choose} channel={channel} />
      {channel && <Before past={channel} what="post" service="buffer" />}
      {channel && !channel.problem && !onItsWay && (
        <>
          <fieldset>
            <legend>What Buffer makes of it</legend>
            <Option
              checked={!scheduling}
              onChoose={() => plan(false)}
              hint="Nobody sees it until you publish it in Buffer."
            >
              A draft
            </Option>
            <Option
              checked={scheduling}
              disabled={reasons.length > 0}
              onChoose={() => plan(true)}
              hint={
                reasons.length > 0
                  ? reasons.join(" ")
                  : "Buffer publishes it then. Nobody is asked again."
              }
            >
              {offer.date === null
                ? "A post for its day"
                : `A post for ${weekdayText(offer.date)}`}
            </Option>
            {scheduling && (
              <Time
                value={at}
                onChange={(value) => {
                  setTime(value);
                  setNow(new Date());
                }}
                zone={zone}
                due={due}
                clock={clock?.time ?? null}
                error={
                  at === ""
                    ? "Enter a time."
                    : otherDay
                      ? "The clock of the channel skips this time on that day. Choose another one."
                      : past
                        ? "This time has passed."
                        : undefined
                }
              />
            )}
          </fieldset>
          <Reasons notes={channel.notes} />
          <Text offer={offer} channel={channel} />
        </>
      )}
      {send.error && <Problem title="The post was not sent" error={send.error} />}
      <div className="actions">
        {!onItsWay && (
          <button
            type="submit"
            className="primary"
            disabled={!channel || channel.problem !== null || send.isPending}
          >
            {there
              ? `Send a second ${scheduling ? "post" : "draft"} to Buffer`
              : scheduling
                ? "Schedule in Buffer"
                : "Send draft to Buffer"}
          </button>
        )}
        <button type="button" onClick={onClose}>
          {onItsWay ? "Close" : "Cancel"}
        </button>
      </div>
    </form>
  );
}

function ChannelField({
  offer,
  chosen,
  onChoose,
  channel,
}: {
  offer: PostOffer;
  chosen: string;
  onChoose: (id: string) => void;
  channel: Channel | undefined;
}) {
  const id = useId();
  const fitting = offer.channels.filter((candidate) => candidate.fits);
  const others = offer.channels.filter((candidate) => !candidate.fits);
  const options = (channels: Channel[]) =>
    channels.map(({ id, name, network }) => (
      <option key={id} value={id}>
        {name} ({network})
      </option>
    ));
  return (
    <FieldFrame
      id={id}
      label="Channel"
      hint={
        fitting.length === 0 &&
        `This post was written for ${offer.platform}, and Buffer has no such channel.`
      }
      error={channel?.problem ?? undefined}
    >
      {(shared) => (
        <select {...shared} value={chosen} onChange={(event) => onChoose(event.target.value)}>
          {!channel && <option value="">Choose a channel</option>}
          {fitting.length > 0 && others.length > 0 ? (
            <>
              <optgroup label={`For ${offer.platform}`}>{options(fitting)}</optgroup>
              <optgroup label="Other networks">{options(others)}</optgroup>
            </>
          ) : (
            options(offer.channels)
          )}
        </select>
      )}
    </FieldFrame>
  );
}

function Option({
  checked,
  disabled = false,
  hint,
  onChoose,
  children,
}: {
  checked: boolean;
  disabled?: boolean;
  hint: string;
  onChoose: () => void;
  children: string;
}) {
  const id = useId();
  return (
    <div className="option">
      <label className="choice">
        <input
          type="radio"
          name="made"
          checked={checked}
          disabled={disabled}
          aria-describedby={id}
          onChange={onChoose}
        />
        {children}
      </label>
      <p className="hint" id={id}>
        {hint}
      </p>
    </div>
  );
}

function Time({
  value,
  onChange,
  zone,
  due,
  clock,
  error,
}: {
  value: string;
  onChange: (time: string) => void;
  zone: string;
  due: Date | null;
  /** What the clock of the channel says then. It is another time if the clock skips this one. */
  clock: string | null;
  error: string | undefined;
}) {
  const id = useId();
  const here = Intl.DateTimeFormat().resolvedOptions().timeZone;
  return (
    <FieldFrame
      id={id}
      className="time"
      label="Time"
      hint={
        <>
          In the time zone of the channel, {zone.replaceAll("_", " ")}.
          {clock !== null &&
            clock !== value &&
            ` The clocks change there on that day and skip ${value}, so Buffer publishes it at ${clock}.`}
          {zone !== here && due && ` For you that is ${moment(due.toISOString())}.`}
        </>
      }
      error={error}
    >
      {(shared) => (
        <input
          {...shared}
          type="time"
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
      )}
    </FieldFrame>
  );
}

/** Exactly what Buffer gets, and what it does not get. */
function Text({ offer, channel }: { offer: PostOffer; channel: Channel }) {
  const { length, limit, network } = channel;
  const long = limit !== null && length > limit;
  return (
    <section className="goes" aria-label="The text that Buffer gets">
      <p className="text">{offer.text}</p>
      <p className={long ? "count caution" : "count"}>
        {limit === null
          ? count(length, "character")
          : `${length} of ${count(limit, "character")} on ${network}`}
      </p>
      {offer.picture && (
        <p className="hint">Without a picture. The idea for one: {offer.picture}</p>
      )}
      {!offer.link && (
        <p className="hint">Without a link, because the campaign has no landing page.</p>
      )}
    </section>
  );
}
