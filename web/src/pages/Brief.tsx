import { useIsMutating, useMutation } from "@tanstack/react-query";
import {
  type Ref,
  type SubmitEvent,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import { useNavigate, useOutletContext } from "react-router";
import {
  type BriefDraft,
  type Campaign,
  type CampaignType,
  type NewCampaign,
  api,
} from "../api/client";
import { BRIEF_LIMITS, CHANNELS_LIMIT, CHANNEL_LIMIT, NAME_LIMIT } from "../api/limits";
import { useCampaignTypes, useStoreCampaign } from "../api/queries";
import { TURNS } from "../api/sources";
import { BriefOptions } from "../components/BriefOptions";
import { LeaveGuard, SAME_PAGE } from "../components/LeaveGuard";
import { AudienceChoice } from "../components/audiences/AudienceChoice";
import { BrandChoice } from "../components/brands/BrandChoice";
import { TypeSuggestion } from "../components/campaigns/TypeSuggestion";
import { BriefDetails, OnlyEditors } from "../components/members/Details";
import { type SourceDraft, sameSource } from "../components/sources/SourceForm";
import { Sources } from "../components/sources/Sources";
import { Field, Loading, Notice, Problem, focusProblem } from "../components/ui";
import { type SaveState, useAutosave } from "../lib/autosave";
import { optionsFit } from "../lib/brief";
import { lengthOf } from "../lib/limits";
import { useMayWrite } from "../lib/may";
import { BRIEF_LABELS as LABELS, count, list } from "../lib/text";

/** What the brief says, and how the name is written. Any other channel can be typed in. */
const CHANNELS: Record<string, string> = {
  email: "Email",
  instagram: "Instagram",
  facebook: "Facebook",
  linkedin: "LinkedIn",
  x: "X",
  tiktok: "TikTok",
  "google search": "Google Search",
};
const EMPTY: BriefDraft = {
  product_name: "",
  product_description: "",
  target_audience: "",
  goal: "",
  tone: "",
  channels: [],
  objective: null,
  budget: null,
  duration_weeks: null,
  key_messages: [],
  exclusions: [],
  language: null,
};
/** The fields that a plan needs. */
const NEEDED = [
  "product_name",
  "product_description",
  "target_audience",
  "goal",
  "tone",
  "channels",
] as const;
type Needed = (typeof NEEDED)[number];
const UNNAMED = "Untitled campaign";
export const SAVE = ["save-brief"];
const FORM = "brief-form";

interface Handle {
  /** The campaign has this revision now, because one of its sources was changed here. */
  follow: (revision: number) => void;
}

export function Brief() {
  const campaign = useOutletContext<Campaign | null>();
  const types = useCampaignTypes();
  const mayEdit = useMayWrite();
  // "Use the saved one" starts the form again from what the server has.
  const [copy, setCopy] = useState(0);
  // The form was left and opened again before its last save was through: that save comes first,
  // or the form would start from the text and the revision before it.
  const saving = useIsMutating({ mutationKey: SAVE });
  const [open, setOpen] = useState(saving === 0);
  if (!open && saving === 0) setOpen(true);
  const form = useRef<Handle>(null);
  // Not in the form of the brief, which can start again: that would drop what is typed here.
  const [source, setSource] = useState<SourceDraft | null>(null);
  if (types.isPending || !open) return <Loading what="the brief" />;
  if (types.error) {
    return (
      <Problem
        title="The campaign types could not be loaded"
        error={types.error}
        retry={() => void types.refetch()}
      />
    );
  }
  const sources = (
    <Sources
      campaign={campaign}
      draft={source}
      onDraft={setSource}
      follow={(revision) => form.current?.follow(revision)}
    />
  );
  if (!mayEdit) {
    if (!campaign) return <OnlyEditors what="a campaign" />;
    return (
      <>
        <BriefDetails
          campaign={campaign}
          type={types.data.find(({ id }) => id === campaign.workflow)?.name ?? campaign.workflow}
          channels={campaign.brief.channels.map((name) => CHANNELS[name.toLowerCase()] ?? name)}
        />
        {sources}
      </>
    );
  }
  return (
    <>
      <BriefForm
        key={copy}
        ref={form}
        saved={campaign}
        types={types.data}
        entering={source !== null && !sameSource(source)}
        restart={() => setCopy(copy + 1)}
      />
      {sources}
      <div className="actions">
        <button type="submit" form={FORM} className="primary">
          Review the plan
        </button>
        <span className="hint">Nothing is generated before you approve the plan.</span>
      </div>
    </>
  );
}

function BriefForm({
  ref,
  saved,
  types,
  entering,
  restart,
}: {
  ref: Ref<Handle>;
  saved: Campaign | null;
  types: CampaignType[];
  /** A source has been typed in and is not saved. */
  entering: boolean;
  restart: () => void;
}) {
  const navigate = useNavigate();
  const store = useStoreCampaign();
  const [form, setForm] = useState<NewCampaign>({
    name: saved?.name ?? "",
    workflow: saved?.workflow ?? types[0]?.id ?? "",
    brief: saved?.brief ?? EMPTY,
    brand_id: saved?.brand?.id ?? null,
    audience: saved?.audience ?? null,
  });
  const [checked, setChecked] = useState(false);
  const [attempts, setAttempts] = useState(0);
  const element = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (attempts > 0) focusProblem(element.current);
  }, [attempts]);
  // What the next save builds on. It moves with every save of this form, and only then.
  const base = useRef(saved && { id: saved.id, revision: saved.revision });
  useImperativeHandle(ref, () => ({
    follow: (revision) => {
      // A higher number says that the campaign was changed somewhere else too. That is a conflict.
      if (base.current?.revision === revision - 1) base.current = { ...base.current, revision };
    },
  }));

  const save = useMutation({
    mutationKey: SAVE,
    scope: TURNS,
    mutationFn: async (value: NewCampaign) => {
      const name = value.name.trim() || value.brief.product_name.trim() || UNNAMED;
      // The choice stays in the form, for the way back to a type that takes a brand.
      const takesBrand = types.find((option) => option.id === value.workflow)?.takes_brand;
      const body = { ...value, name, brand_id: (takesBrand && value.brand_id) || null };
      const first = base.current === null;
      const result = base.current
        ? await api.update(base.current.id, { ...body, revision: base.current.revision })
        : await api.create(body);
      base.current = { id: result.id, revision: result.revision };
      store(result);
      // Only if the form is still open: the first save may finish after the page was left.
      if (first && window.location.pathname.endsWith("/new/brief")) {
        await navigate(`/campaigns/${result.id}/brief`, { replace: true, state: SAME_PAGE });
      }
    },
  });
  const { state, change, flush } = useAutosave(save.mutateAsync);

  // The assistant changed the brief, as the user asked. With nothing unsaved here, show it.
  useEffect(() => {
    const behind = saved && base.current && saved.revision > base.current.revision;
    if (behind && state.status === "saved" && fits(form)) restart();
  }, [saved, state.status, form, restart]);

  const update = (part: Partial<NewCampaign>) => {
    const next = { ...form, ...part };
    setForm(next);
    if (fits(next)) change(next);
  };
  const updateBrief = (part: Partial<BriefDraft>) =>
    update({ brief: { ...form.brief, ...part } });

  const missing = NEEDED.filter((name) => {
    const value = form.brief[name];
    return typeof value === "string" ? !value.trim() : value.length === 0;
  });
  const missingError = (name: Needed) =>
    checked && missing.includes(name) ? "Needed for the plan" : undefined;

  const review = async (event: SubmitEvent) => {
    event.preventDefault();
    setChecked(true);
    if (missing.length > 0 || !fits(form)) {
      setAttempts(attempts + 1);
      return;
    }
    if ((await flush()) && base.current) await navigate(`/campaigns/${base.current.id}/plan`);
  };

  const settle = useMutation({
    mutationFn: async (keep: "mine" | "saved") => {
      if (!base.current) return;
      const current = await api.campaign(base.current.id);
      if (keep === "mine") {
        base.current = { id: current.id, revision: current.revision };
        change(form);
        await flush();
      } else {
        store(current);
        restart();
      }
    },
  });

  const kept = !fits(form) || state.status === "failed" || state.status === "conflict";
  const type = types.find((candidate) => candidate.id === form.workflow);
  return (
    <form
      ref={element}
      id={FORM}
      className="brief panel"
      onSubmit={(event) => void review(event)}
      noValidate
    >
      <LeaveGuard active={kept || entering}>
        {[
          kept && "Your last changes to the brief are not saved.",
          entering && "The source that you entered is not saved.",
        ]
          .filter(Boolean)
          .join(" ")}
      </LeaveGuard>
      <SaveLine
        empty={saved === null && state.status === "saved" && fits(form)}
        state={fits(form) ? state : { status: "failed", message: REFUSED }}
      />
      {state.status === "conflict" && (
        <Notice
          kind="error"
          title="This campaign was changed after you opened it"
          actions={
            <>
              <button type="button" disabled={settle.isPending} onClick={() => settle.mutate("saved")}>
                Use the saved one
              </button>
              <button type="button" disabled={settle.isPending} onClick={() => settle.mutate("mine")}>
                Keep what is on this page
              </button>
            </>
          }
        >
          {state.message} It is on this page only. {settle.error?.message}
        </Notice>
      )}
      {(saved?.content.length ?? 0) > 0 && (
        <p className="hint">
          Texts keep the version they have. If you change the brief, the brand or a source, they are
          marked until you generate again.
        </p>
      )}
      <Field
        label="Campaign name"
        hint="No text uses it. Without a name, the product name is used."
        value={form.name}
        onText={(name) => update({ name })}
        max={NAME_LIMIT}
      />
      <div className="field">
        <label htmlFor="type">Type</label>
        <select
          id="type"
          value={form.workflow}
          aria-describedby="type-hint"
          onChange={(event) => update({ workflow: event.target.value, skip_steps: undefined })}
        >
          {types.map((option) => (
            <option key={option.id} value={option.id}>
              {option.name}
            </option>
          ))}
        </select>
        {type && (
          <p className="hint" id="type-hint">
            Writes: {list(type.deliverables.map((d) => d.title.toLowerCase()))}.
          </p>
        )}
      </div>
      <TypeSuggestion
        brief={form.brief}
        complete={missing.length === 0 && fits(form)}
        types={types}
        choice={{
          workflow: form.workflow,
          skip_steps:
            form.skip_steps ?? (saved?.workflow === form.workflow ? saved.skip_steps : []),
        }}
        onUse={update}
      />
      {type?.takes_brand && (
        <BrandChoice
          value={form.brand_id ?? null}
          saved={saved?.brand ?? null}
          onChange={(brand_id) => update({ brand_id })}
        />
      )}
      <h2>Brief</h2>
      <Field
        label={LABELS.product_name}
        value={form.brief.product_name}
        onText={(product_name) => updateBrief({ product_name })}
        max={BRIEF_LIMITS.product_name}
        error={missingError("product_name")}
        required
      />
      <Field
        label={LABELS.product_description}
        hint="What it is, what it does and what it costs. The writers know only what is here."
        rows={6}
        value={form.brief.product_description}
        onText={(product_description) => updateBrief({ product_description })}
        max={BRIEF_LIMITS.product_description}
        error={missingError("product_description")}
        required
      />
      <Field
        label={LABELS.target_audience}
        hint="Who should buy or use it."
        rows={3}
        value={form.brief.target_audience}
        onText={(target_audience) => updateBrief({ target_audience })}
        max={BRIEF_LIMITS.target_audience}
        error={missingError("target_audience")}
        required
      />
      <AudienceChoice
        campaign={saved?.id ?? null}
        use={form.audience ?? null}
        text={form.brief.target_audience}
        onChange={(audience, target_audience) =>
          update({ audience, brief: { ...form.brief, target_audience } })
        }
      />
      <Field
        label={LABELS.goal}
        hint="What people should do, for example sign up for the trial."
        value={form.brief.goal}
        onText={(goal) => updateBrief({ goal })}
        max={BRIEF_LIMITS.goal}
        error={missingError("goal")}
        required
      />
      <Field
        label={LABELS.tone}
        hint="For example: plain, friendly, no jargon."
        value={form.brief.tone}
        onText={(tone) => updateBrief({ tone })}
        max={BRIEF_LIMITS.tone}
        error={missingError("tone")}
        required
      />
      <Channels
        value={form.brief.channels}
        onChange={(channels) => updateBrief({ channels })}
        error={missingError("channels")}
      />
      <BriefOptions
        value={form.brief}
        used={type?.brief_options ?? []}
        // What the server said is about the duration that it has.
        clash={
          saved && form.brief.duration_weeks === saved.brief.duration_weeks
            ? saved.duration_problem
            : null
        }
        onChange={updateBrief}
      />
      {checked && missing.length > 0 && (
        <Notice kind="error" title="The plan needs a complete brief">
          Missing: {list(missing.map((name) => LABELS[name].toLowerCase()))}.
        </Notice>
      )}
    </form>
  );
}

const REFUSED = "A field needs a change first. It is marked.";

/** Whether the server would take it. If not, it stays on the page until it is changed. */
function fits({ name, brief }: NewCampaign): boolean {
  return (
    lengthOf(name) <= NAME_LIMIT &&
    brief.channels.length <= CHANNELS_LIMIT &&
    brief.channels.every((channel) => lengthOf(channel) <= CHANNEL_LIMIT) &&
    (Object.keys(BRIEF_LIMITS) as (keyof typeof BRIEF_LIMITS)[]).every(
      (field) => lengthOf(brief[field]) <= BRIEF_LIMITS[field],
    ) &&
    optionsFit(brief)
  );
}

function SaveLine({ state, empty }: { state: SaveState; empty: boolean }) {
  const text = {
    saved: "All changes are saved.",
    waiting: "Saving...",
    saving: "Saving...",
    failed: `Not saved. ${"message" in state ? state.message : ""}`,
    conflict: "Not saved.",
  }[state.status];
  return (
    <p className={state.status === "failed" ? "saveline error" : "saveline"} role="status">
      {empty ? "This is saved as a draft while you write." : text}
    </p>
  );
}

function Channels({
  value,
  onChange,
  error,
}: {
  value: string[];
  onChange: (channels: string[]) => void;
  error: string | undefined;
}) {
  const known = (channel: string) => channel.toLowerCase() in CHANNELS;
  const [other, setOther] = useState(value.filter((channel) => !known(channel)).join(", "));
  const typed = (text: string) =>
    text
      .split(",")
      .map((channel) => channel.trim())
      .filter(Boolean);
  const tooLong = typed(other).find((channel) => channel.length > CHANNEL_LIMIT);
  return (
    <fieldset
      aria-describedby={error ? "channels-error" : undefined}
      aria-invalid={error ? true : undefined}
    >
      <legend>{LABELS.channels}</legend>
      <div className="choices">
        {Object.entries(CHANNELS).map(([channel, name]) => (
          <label key={channel}>
            <input
              type="checkbox"
              checked={value.some((chosen) => chosen.toLowerCase() === channel)}
              onChange={(event) =>
                onChange(
                  event.target.checked
                    ? [...value, channel]
                    : value.filter((chosen) => chosen.toLowerCase() !== channel),
                )
              }
            />
            {name}
          </label>
        ))}
      </div>
      {error && (
        <p className="error" id="channels-error">
          {error}
        </p>
      )}
      <Field
        label="Other channels"
        hint="Separate them with commas."
        value={other}
        error={
          tooLong && `${count(tooLong.length, "character")} in one channel, ${CHANNEL_LIMIT} fit`
        }
        onText={(text) => {
          setOther(text);
          onChange([...value.filter(known), ...typed(text).filter((channel) => !known(channel))]);
        }}
      />
    </fieldset>
  );
}
