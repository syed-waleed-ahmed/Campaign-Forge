import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  type KeyboardEvent,
  type ReactNode,
  type SubmitEvent,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { useMatch } from "react-router";
import { type Assistant as Conversation, type Campaign, type Turn, api } from "../../api/client";
import { keys, useAssistant } from "../../api/queries";
import { overLimit } from "../../lib/limits";
import { useMay } from "../../lib/may";
import { count, duration, list } from "../../lib/text";
import { Confirm, Field, Loading, Notice, Problem, State, Tag } from "../ui";
import { ProposalCard } from "./Proposal";
import "./assistant.css";

/** As in docs/openapi.json. */
const LIMIT = 1500;

/**
 * The panel next to a campaign's page: questions, answers, and proposals that wait for the
 * user. The page behind it stays as it is.
 */
export function Assistant({
  campaign,
  question,
  onQuestion,
  onClose,
}: {
  campaign: Campaign;
  /** What is typed and not sent. The page keeps it while the panel is closed. */
  question: string;
  onQuestion: (question: string) => void;
  onClose: () => void;
}) {
  // The text on the page, so that "this text" means something. The brand check is no text.
  const open = useMatch("/campaigns/:id/content/:page")?.params.page;
  const itemId = campaign.content.find((item) => item.id === open)?.id ?? null;
  const client = useQueryClient();
  const talk = useAssistant(campaign.id);
  const mayEdit = useMay("edit");
  const [clearing, setClearing] = useState(false);
  const panel = useRef<HTMLElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const turns = talk.data?.turns ?? [];
  const last = turns.at(-1);
  const working = last?.state === "working";

  const write = () => panel.current?.querySelector("textarea")?.focus();
  useEffect(write, []);
  // The newest message is what the user waits for.
  const progress = `${last?.id ?? ""} ${last?.state ?? ""}`;
  useLayoutEffect(() => {
    const element = log.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [progress]);

  const act = useMutation({
    mutationFn: (request: () => Promise<Conversation | undefined>) => request(),
    onSuccess: (conversation) => {
      client.setQueryData<Conversation>(
        keys.assistant(campaign.id),
        (current) => conversation ?? (current && { ...current, turns: [], older: 0 }),
      );
      write();
    },
    // Another window may have asked or deleted something.
    onError: () => client.invalidateQueries({ queryKey: keys.assistant(campaign.id) }),
  });

  const stop = () => act.mutate(() => api.stopAnswer(campaign.id));
  const askAgain = () => act.mutate(() => api.askAgain(campaign.id));
  const forget = () => act.mutate(() => api.forgetConversation(campaign.id));

  const blocked =
    working || act.isPending || !question.trim() || overLimit(question, { max: LIMIT, per: "text" }) !== undefined;
  const send = (event: SubmitEvent | KeyboardEvent) => {
    event.preventDefault();
    if (blocked) return;
    act.mutate(() => api.ask(campaign.id, question.trim(), itemId), {
      onSuccess: () => onQuestion(""),
    });
  };

  return (
    <section
      ref={panel}
      id="assistant"
      className="assistant"
      aria-labelledby="assistant-title"
      onKeyDown={(event) => {
        if (event.key === "Escape" && !clearing) onClose();
      }}
      onClick={(event) => {
        // On a narrow screen the panel would cover the page that a link in it opens.
        const link = event.target instanceof Element && event.target.closest("a");
        if (link && window.matchMedia("(width < 75rem)").matches) onClose();
      }}
    >
      <div className="heading">
        <h2 id="assistant-title">Assistant</h2>
        <div className="actions">
          {mayEdit && turns.length > 0 && (
            <button type="button" disabled={act.isPending} onClick={() => setClearing(true)}>
              Delete messages
            </button>
          )}
          <button type="button" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
      <div ref={log} className="log" role="log" aria-label="Conversation" tabIndex={0}>
        {talk.isPending && <Loading what="the conversation" />}
        {talk.error && (
          <Problem
            title="The conversation could not be loaded"
            error={talk.error}
            retry={() => void talk.refetch()}
          />
        )}
        {talk.data && turns.length === 0 && (mayEdit ? <Empty /> : <p>Nobody has asked yet.</p>)}
        {(talk.data?.older ?? 0) > 0 && (
          <p className="hint">{count(talk.data?.older ?? 0, "older message")} not shown.</p>
        )}
        {turns.map((turn) => (
          <Message key={turn.id} turn={turn} campaign={campaign}>
            {turn === last && turn.state === "working" && (
              <div className="actions">
                <State mark="active">Working...</State>
                {mayEdit && (
                  <button type="button" disabled={act.isPending} onClick={stop}>
                    Stop
                  </button>
                )}
              </div>
            )}
            {mayEdit && turn === last && (turn.state === "failed" || turn.state === "stopped") && (
              <button type="button" disabled={act.isPending} onClick={askAgain}>
                Ask again
              </button>
            )}
          </Message>
        ))}
      </div>
      {mayEdit ? (
        <form onSubmit={send} noValidate>
          {act.error && <Problem title="That did not work" error={act.error} />}
          <div
            onKeyDown={(event) => {
              if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) send(event);
            }}
          >
            <Field
              label="Your message"
              rows={3}
              value={question}
              onText={onQuestion}
              max={LIMIT}
            />
          </div>
          <div className="actions">
            <button type="submit" className="primary" disabled={blocked}>
              Send
            </button>
            <span className="hint">
              {count(talk.data?.expected_calls ?? 1, "model call")}
              <span className="keys">. Ctrl+Enter sends too.</span>
            </span>
          </div>
        </form>
      ) : (
        <p className="hint">Only an editor can ask the assistant.</p>
      )}
      {clearing && (
        <Confirm
          title="Delete the conversation?"
          confirm="Delete it"
          cancel="Keep it"
          onCancel={() => setClearing(false)}
          onConfirm={() => {
            setClearing(false);
            forget();
          }}
        >
          All messages about this campaign are deleted, with the proposals in them. Changes that
          you applied stay.
        </Confirm>
      )}
    </section>
  );
}

function Empty() {
  return (
    <div className="empty">
      <p>
        Ask about the brief, the texts and the runs of this campaign, or ask for a change. You see
        every change before it is made.
      </p>
      <p>For example:</p>
      <ul>
        <li>Which texts were written from an older brief?</li>
        <li>Change the tone to calm and warm.</li>
        <li>Make the second email shorter.</li>
      </ul>
    </div>
  );
}

function Message({
  turn,
  campaign,
  children,
}: {
  turn: Turn;
  campaign: Campaign;
  children: ReactNode;
}) {
  const about = campaign.content.find((item) => item.id === turn.about);
  return (
    <article className="message">
      <h3>
        {turn.asked_by ? (
          <span className="sub">{turn.asked_by} asked: </span>
        ) : (
          <span className="hidden">You asked: </span>
        )}
        {turn.question}
      </h3>
      {about && <p className="sub">Asked at: {about.title}</p>}
      {/* A model wrote it, so it is shown as text and never as markup. */}
      {turn.answer && (
        <p className="answer">
          {turn.answer} {turn.simulated && <Tag>Simulated</Tag>}
        </p>
      )}
      {turn.unknown_numbers.length > 0 && (
        <p className="sub caution">
          Not in the data of this campaign: {list(turn.unknown_numbers)}. Check before you use it.
        </p>
      )}
      {turn.proposals.map((proposal) => (
        <ProposalCard key={proposal.id} campaign={campaign} proposal={proposal} />
      ))}
      {turn.refused.length > 0 && (
        <div className="sub">
          Left out of the answer:
          <ul>
            {turn.refused.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </div>
      )}
      {turn.state === "failed" && (
        <Notice kind="warning" title="No answer">
          {turn.error}
          {turn.retry_after !== null &&
            ` The provider asks to wait ${duration(turn.retry_after)}.`}
        </Notice>
      )}
      {turn.state === "stopped" && (
        <p className="sub">It was stopped before there was an answer.</p>
      )}
      {children}
    </article>
  );
}
