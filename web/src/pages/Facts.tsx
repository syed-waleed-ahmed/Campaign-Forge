import { useMutation } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import {
  type MouseEvent,
  type MouseEventHandler,
  useEffect,
  useRef,
  useState,
} from "react";
import { Link } from "react-router";
import type { Campaign } from "../api/client";
import {
  type Fact,
  type FactSheet,
  type Given,
  factsApi,
  useFacts,
  useRefresh,
  useStoreFacts,
} from "../api/facts";
import { type Draft, FactForm, KINDS, sameValues, valuesOf } from "../components/FactForm";
import { LeaveGuard } from "../components/LeaveGuard";
import { OldTexts, holding } from "../components/OldTexts";
import { Confirm, Loading, Problem } from "../components/ui";
import { useMay } from "../lib/may";
import { useNews } from "../lib/news";
import { BRIEF_LABELS } from "../lib/text";
import { useCurrentCampaign } from "./Campaign";
import "./facts.css";

/** What the texts of a campaign may state as a fact. */
export function Facts() {
  const campaign = useCurrentCampaign();
  const facts = useFacts(campaign.id);
  if (facts.data) return <Sheet campaign={campaign} sheet={facts.data} />;
  if (facts.isPending) return <Loading what="the facts" />;
  return (
    <Problem
      title="The facts could not be loaded"
      error={facts.error}
      retry={() => void facts.refetch()}
    />
  );
}

function Sheet({ campaign, sheet }: { campaign: Campaign; sheet: FactSheet }) {
  const store = useStoreFacts(campaign.id);
  const refresh = useRefresh(campaign.id);
  // One form at a time, so that there is one answer to "is this saved?".
  const [draft, setDraft] = useState<Draft | null>(null);
  const open = useFormFocus(draft, setDraft);
  const { heading, news, tell } = useNews();
  const [removing, setRemoving] = useState<Fact | null>(null);
  const edited = sheet.facts.find((fact) => fact.id === draft?.fact?.id);
  const dirty = draft !== null && !sameValues(draft);
  const old = sheet.facts.filter((fact) => fact.old_texts.length > 0 || fact.old_brief);
  const nothing = sheet.facts.length === 0;
  const mayEdit = useMay("edit");

  const remove = useMutation({
    mutationFn: (fact: Fact) => factsApi.remove(campaign.id, fact),
    onSuccess: (saved, fact) => {
      store(saved);
      tell(`${fact.label} is removed.`);
    },
    onError: refresh,
  });

  const saved = (next: FactSheet, { fact, values }: Draft) => {
    store(next);
    const known = new Set(sheet.facts.map(({ id }) => id));
    const now = next.facts.find(({ id }) => (fact ? id === fact.id : !known.has(id)));
    const [brief, texts] = [Boolean(now?.old_brief), now?.old_texts.length ?? 0];
    const older = `${holding(brief, texts, "has", "have")} an older value.`;
    tell(`${values.label.trim()} is saved. ${brief || texts > 0 ? older : ""}`.trim());
    setDraft(null);
  };
  const form = draft && (
    <FactForm
      key={draft.fact?.id ?? draft.replaces ?? "new"}
      campaign={campaign.id}
      draft={draft}
      current={edited ?? null}
      onChange={(next) => {
        setDraft(next);
        tell("");
      }}
      onSaved={saved}
      onClose={() => setDraft(null)}
    />
  );

  return (
    <>
      <h2 ref={heading} tabIndex={-1}>
        Fact sheet
      </h2>
      <p className="lead">
        What your texts may state. If a price, percentage, rating, date or large number in a text is
        neither here nor in the brief, the text gets a note.
      </p>
      <p className="saveline" role="status">
        {news}
      </p>
      {old.length > 0 && <OldTexts campaign={campaign} facts={old} tell={tell} />}
      {remove.error && <Problem title="The fact was not removed" error={remove.error} />}

      {!nothing && (
        <table className="facts">
          <caption className="hidden">Facts that you entered</caption>
          <thead>
            <tr>
              <th scope="col">Fact</th>
              <th scope="col">Value</th>
              <th scope="col">Source</th>
              <th scope="col">
                <span className="hidden">Change</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {sheet.facts.map((fact) =>
              fact === edited ? (
                <tr key={fact.id}>
                  <td colSpan={4}>{form}</td>
                </tr>
              ) : (
                <Row
                  key={fact.id}
                  fact={fact}
                  locked={dirty || remove.isPending}
                  onEdit={open({
                    fact,
                    base: fact.revision,
                    values: valuesOf(fact),
                    replaces: null,
                  })}
                  onRemove={() => setRemoving(fact)}
                />
              ),
            )}
          </tbody>
        </table>
      )}
      {!mayEdit ? (
        nothing && <p>Nobody has added a fact yet. An editor can do it.</p>
      ) : draft && !edited ? (
        <div className="panel">{form}</div>
      ) : (
        <button
          type="button"
          id="add-fact"
          className={nothing ? "primary" : undefined}
          disabled={dirty}
          onClick={open(newDraft())}
        >
          <Plus />
          Add a fact
        </button>
      )}

      {sheet.given.length > 0 && (
        <GivenFigures
          campaign={campaign.id}
          sheet={sheet}
          locked={dirty}
          onReplace={(given) => open(newDraft(given))}
        />
      )}

      {removing && (
        <Confirm
          title={`Remove ${removing.label}?`}
          confirm="Remove it"
          cancel="Keep it"
          onCancel={() => setRemoving(null)}
          onConfirm={() => {
            setRemoving(null);
            remove.mutate(removing);
          }}
        >
          Texts that state it get a note again. The texts themselves do not change.
        </Confirm>
      )}
      <LeaveGuard active={dirty}>The fact that you entered is not saved.</LeaveGuard>
    </>
  );
}

/** Opens a form from a button, and goes back to that button when the form is closed. */
function useFormFocus(draft: Draft | null, setDraft: (draft: Draft) => void) {
  const opener = useRef("");
  useEffect(() => {
    if (draft === null && document.activeElement === document.body) {
      document.getElementById(opener.current)?.focus();
    }
  }, [draft]);
  return (next: Draft) => (event: MouseEvent) => {
    opener.current = event.currentTarget.id;
    setDraft(next);
  };
}

function newDraft(given?: Given): Draft {
  return {
    fact: null,
    base: 0,
    values: { label: "", kind: given?.kind ?? "price", value: "", source: "" },
    replaces: given?.value ?? null,
  };
}

function Row({
  fact,
  locked,
  onEdit,
  onRemove,
}: {
  fact: Fact;
  locked: boolean;
  onEdit: MouseEventHandler;
  onRemove: () => void;
}) {
  const kind = KINDS[fact.kind].name;
  const mayEdit = useMay("edit");
  return (
    <tr>
      <th scope="row">
        {fact.label}
        {fact.label.toLowerCase() !== kind.toLowerCase() && <span className="sub">{kind}</span>}
      </th>
      <td>
        {fact.value}
        {fact.former.length > 0 && <span className="sub">Before: {fact.former.join("; ")}</span>}
        {/* In the place of the column for it, on a small screen. */}
        {fact.source && <span className="sub narrow">Source: {fact.source}</span>}
      </td>
      <td>{fact.source}</td>
      <td className="actions">
        {mayEdit && (
          <>
            <button
              type="button"
              className="icon quiet"
              id={`edit-${fact.id}`}
              title={`Edit ${fact.label}`}
              disabled={locked}
              onClick={onEdit}
            >
              <Pencil />
              <span className="hidden">Edit {fact.label}</span>
            </button>
            <button
              type="button"
              className="icon quiet"
              title={`Remove ${fact.label}`}
              disabled={locked}
              onClick={onRemove}
            >
              <Trash2 />
              <span className="hidden">Remove {fact.label}</span>
            </button>
          </>
        )}
      </td>
    </tr>
  );
}

const briefLabel = (field: string) =>
  BRIEF_LABELS[field as keyof typeof BRIEF_LABELS].toLowerCase();
const DAYS: Record<string, string> = { start: "First day", end: "Last day" };

/** What the campaign says anyway. It backs the texts too, and is changed where it stands. */
function GivenFigures({
  campaign,
  sheet,
  locked,
  onReplace,
}: {
  campaign: string;
  sheet: FactSheet;
  locked: boolean;
  onReplace: (given: Given) => MouseEventHandler;
}) {
  const mayEdit = useMay("edit");
  const newer = (given: Given) => sheet.facts.find((fact) => fact.id === given.replaced_by);
  return (
    <section className="given" aria-labelledby="given">
      <h2 id="given">Already known</h2>
      <p className="hint">
        Read from the brief and the campaign dates. Your texts may state these too.
      </p>
      <table>
        <caption className="hidden">Figures in the brief and the campaign dates</caption>
        <thead>
          <tr>
            <th scope="col">Value</th>
            <th scope="col">Where</th>
            <th scope="col">
              <span className="hidden">Change</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {sheet.given.map((given) => {
            const fact = newer(given);
            return (
              <tr key={`${given.field} ${given.value}`}>
                <th scope="row">
                  {given.value}
                  {fact && (
                    <span className="sub caution">
                      Your fact {fact.label} is newer: {fact.value}
                    </span>
                  )}
                </th>
                <td>
                  {given.source === "dates" ? (
                    <Link to={`/campaigns/${campaign}/launch`}>{DAYS[given.field]}</Link>
                  ) : (
                    <Link to={`/campaigns/${campaign}/brief`}>Brief, {briefLabel(given.field)}</Link>
                  )}
                </td>
                <td className="actions">
                  {mayEdit && given.source === "brief" && !fact && (
                    <button
                      type="button"
                      id={`newer-${given.field}-${given.value}`}
                      disabled={locked}
                      onClick={onReplace(given)}
                    >
                      New value <span className="hidden">for {given.value}</span>
                    </button>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}
