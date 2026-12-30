import { useMutation } from "@tanstack/react-query";
import { PencilLine } from "lucide-react";
import { type SubmitEvent, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router";
import { type Campaign, type Content, type ContentSummary, api } from "../../api/client";
import { useRefinable, useSession, useStoreCampaign } from "../../api/queries";
import { RunPanel } from "../../pages/ContentList";
import { overLimit } from "../../lib/limits";
import { groupParts } from "../../lib/parts";
import { blocksNewRun, capital, count } from "../../lib/text";
import { Field, Notice, Problem, State, focusProblem } from "../ui";
import { Offer } from "./Offers";
import "./refine.css";

/** As long as the note of a version, where the request ends up. */
const LIMIT = 500;
const OPTIONS = 3;

/**
 * Asks the model for a change of a text or for options, and shows what came back. The parts,
 * the number of model calls and the reasons against it come from the server.
 */
export function Refine({
  campaign,
  item,
  tools,
  data,
  blocked,
  store,
  tell,
  label,
  lang,
}: {
  campaign: Campaign;
  item: ContentSummary;
  /** Where on the page the button is that opens this. */
  tools: HTMLElement | null;
  /** The data of the newest version. */
  data: unknown;
  /** The text has changes that are not saved. */
  blocked: boolean;
  store: (content: Content) => void;
  tell: (news: string) => void;
  /** How the places in this text are called. */
  label: (place: string) => string;
  /** The language of the text, if the brief named one. */
  lang: string | undefined;
}) {
  const { run } = campaign;
  const [open, setOpen] = useState(false);
  const [asked, setAsked] = useState<{ run: string | null; part: string } | null>(null);
  // The first answer after the start can come before the run says what it is for.
  const seen = asked !== null && asked.run === run?.id;
  const mine = seen || run?.change?.content_id === item.id ? run : null;
  const state = useRefinable(campaign.id, item.id, item.version, mine);
  const opener = useRef<HTMLButtonElement>(null);
  const { data: about } = state;
  const outcome = mine?.status === "completed" && !state.isPlaceholderData ? about?.outcome : null;

  useEffect(() => {
    if (!seen || !outcome) return;
    tell(
      {
        version: `Version ${item.version} is written.`,
        waiting: "Finished. Choose what to do with it.",
        unchanged: "The answer was the same as the text.",
      }[outcome],
    );
  }, [seen, outcome, item.version, tell]);

  const close = () => {
    setOpen(false);
    // The button is there again after the next render.
    requestAnimationFrame(() => opener.current?.focus());
  };

  return (
    <div className="refine">
      {mine?.running && (
        <Working campaign={campaign} part={(mine.change ?? asked)?.part ?? ""} label={label} />
      )}
      {mine && !mine.running && mine.status !== "completed" && mine.status !== "cancelled" && (
        <RunPanel campaign={campaign} run={mine} />
      )}
      {seen && outcome === "version" && (
        <Notice
          title={`Version ${item.version} is written`}
          actions={
            <Link to={`?compare=${item.version - 1}&version=${item.version}`}>
              Compare it with version {item.version - 1}
            </Link>
          }
        />
      )}
      {outcome === "unchanged" && (
        <Notice kind="warning" title="Your last request changed nothing">
          The answer was the same as the text. Say more exactly what should be different.
        </Notice>
      )}
      {about?.offers.map((offer) => (
        <Offer
          key={offer.id}
          campaign={campaign.id}
          item={item}
          offer={offer}
          label={label}
          lang={lang}
          blocked={blocked}
          store={store}
          tell={tell}
        />
      ))}
      {tools &&
        !open &&
        !mine?.running &&
        createPortal(
          <button ref={opener} type="button" onClick={() => setOpen(true)}>
            <PencilLine />
            Ask for a change
          </button>,
          tools,
        )}
      {open && !mine?.running && (
        <section className="ask panel" aria-labelledby={`ask-${item.id}`}>
          <div className="heading">
            <h3 id={`ask-${item.id}`}>Ask for a change</h3>
            <button type="button" onClick={close}>
              Close
            </button>
          </div>
          {state.error && (
            <Problem
              title="What can be changed is not known"
              error={state.error}
              retry={() => void state.refetch()}
            />
          )}
          {about?.refused && <p>{about.refused}</p>}
          {about && !about.refused && (
            <Form
              campaign={campaign}
              item={item}
              data={data}
              parts={about.parts}
              calls={about.expected_calls}
              wholeRefused={about.whole_refused}
              blocked={blocked}
              label={label}
              onStart={(started, part) => {
                setAsked({ run: started, part });
                setOpen(false);
                tell("Working on it.");
              }}
            />
          )}
        </section>
      )}
    </div>
  );
}

function Working({
  campaign,
  part,
  label,
}: {
  campaign: Campaign;
  part: string;
  label: (place: string) => string;
}) {
  const store = useStoreCampaign();
  const cancel = useMutation({ mutationFn: () => api.cancel(campaign.id), onSuccess: store });
  return (
    <div className="working">
      <State mark="active">Working on {part ? label(part) : "the whole text"}</State>
      <button type="button" disabled={cancel.isPending} onClick={() => cancel.mutate()}>
        Cancel
      </button>
      {cancel.error && <Problem title="It was not cancelled" error={cancel.error} />}
    </div>
  );
}

function Form({
  campaign,
  item,
  data,
  parts,
  calls,
  wholeRefused,
  blocked,
  label,
  onStart,
}: {
  campaign: Campaign;
  item: ContentSummary;
  data: unknown;
  parts: string[];
  calls: number;
  wholeRefused: string | null;
  blocked: boolean;
  label: (place: string) => string;
  onStart: (run: string | null, part: string) => void;
}) {
  const id = useId();
  const form = useRef<HTMLFormElement>(null);
  const storeCampaign = useStoreCampaign();
  const session = useSession();
  const choices = groupParts(parts, data);
  const [chosen, setChosen] = useState(wholeRefused ? (choices[0]?.path ?? "") : "");
  const [field, setField] = useState("");
  const [instruction, setInstruction] = useState("");
  const [empty, setEmpty] = useState(false);
  // A new version can have fewer parts than the one the choice was made in.
  const choice = choices.find((choice) => choice.path === chosen);
  const part = choice ? (choice.fields.includes(field) ? field : choice.path) : "";

  useEffect(() => {
    form.current?.querySelector("select")?.focus();
  }, []);

  const start = useMutation({
    mutationFn: (options: number | null) => {
      const body = { base_version: item.version, part, instruction: instruction.trim() };
      return options
        ? api.askForOptions(campaign.id, item.id, { ...body, count: options })
        : api.refine(campaign.id, item.id, body);
    },
    onSuccess: (updated) => {
      storeCampaign(updated);
      onStart(updated.run?.id ?? null, part);
    },
  });
  const { run } = campaign;
  // A generation that failed can still go on. The server keeps it from being replaced.
  const waiting = blocksNewRun(run) || (run !== null && run.can_resume && !run.change);
  const tooLong = overLimit(instruction, { max: LIMIT, per: "text" }) !== undefined;
  const stopped = blocked || waiting || start.isPending || tooLong;
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (stopped) return;
    if (instruction.trim()) start.mutate(null);
    else {
      setEmpty(true);
      requestAnimationFrame(() => focusProblem(form.current));
    }
  };

  return (
    <form ref={form} onSubmit={submit} noValidate>
      <div className="which">
        <div className="field">
          <label htmlFor={`${id}-part`}>Part</label>
          <select
            id={`${id}-part`}
            value={choice?.path ?? ""}
            onChange={(event) => {
              setChosen(event.target.value);
              setField("");
            }}
          >
            {!wholeRefused && <option value="">The whole text</option>}
            {choices.map(({ path, start: text }) => (
              <option key={path} value={path}>
                {label(path)}
                {text && `: ${text}`}
              </option>
            ))}
          </select>
        </div>
        {choice && choice.fields.length > 0 && (
          <div className="field">
            <label htmlFor={`${id}-field`}>Field</label>
            <select
              id={`${id}-field`}
              value={part === choice.path ? "" : part}
              onChange={(event) => setField(event.target.value)}
            >
              <option value="">All of it</option>
              {choice.fields.map((path) => (
                <option key={path} value={path}>
                  {capital(label(path).slice(label(choice.path).length + 2))}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>
      {wholeRefused && <p className="hint">{wholeRefused}</p>}
      <Field
        label="What should be different?"
        hint="For example: shorter, and mention the 2-year warranty."
        rows={2}
        value={instruction}
        onText={(text) => {
          setInstruction(text);
          setEmpty(false);
        }}
        max={LIMIT}
        error={empty ? "Write what should be different." : undefined}
      />
      {blocked && <p className="hint">Save or drop your changes to the text first.</p>}
      {waiting && !blocked && (
        <p className="hint">
          The last run of this campaign is not over.{" "}
          <Link to={`/campaigns/${campaign.id}/content`}>Finish or cancel it</Link> first.
        </p>
      )}
      {start.error && <Problem title="Nothing was started" error={start.error} />}
      <div className="actions">
        <button type="submit" className="primary" disabled={stopped}>
          Write a new version
        </button>
        {part && (
          <button type="button" disabled={stopped} onClick={() => start.mutate(OPTIONS)}>
            Show {OPTIONS} options
          </button>
        )}
      </div>
      <p className="hint">
        {count(calls, "model call")}.{" "}
        {part
          ? "Only this part can change. The rest stays word for word."
          : "The model writes the whole text again, so other sentences can change too."}
        {session.data?.simulated &&
          " The offline demo marks the text as changed. It does not follow your words."}
      </p>
    </form>
  );
}
