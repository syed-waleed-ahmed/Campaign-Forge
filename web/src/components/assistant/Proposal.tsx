import { useIsMutating, useMutation, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useId, useRef } from "react";
import { Link } from "react-router";
import { type Campaign, type Proposal, api } from "../../api/client";
import { keys, useStoreCampaign } from "../../api/queries";
import { placeLabel } from "../../lib/forms";
import { useMay } from "../../lib/may";
import { BRIEF_LABELS, capital, count, list, words } from "../../lib/text";
import { SAVE } from "../../pages/Brief";
import { Problem, State } from "../ui";

/** A change that the assistant suggests, with exactly what it would do. */
export function ProposalCard({ campaign, proposal }: { campaign: Campaign; proposal: Proposal }) {
  const client = useQueryClient();
  const store = useStoreCampaign();
  const mayEdit = useMay("edit");
  const heading = useId();
  const card = useRef<HTMLElement>(null);
  // What is being typed into the brief is saved first, or one of the two would be lost.
  const typing = useIsMutating({ mutationKey: SAVE }) > 0;
  const refresh = () => {
    // What there is to check in a text follows the brief and the fact sheet.
    void client.invalidateQueries({ queryKey: ["content", campaign.id] });
    return client.invalidateQueries({ queryKey: keys.campaign(campaign.id) });
  };
  const apply = useMutation({
    mutationFn: () => api.applyProposal(campaign.id, proposal.id, campaign.revision),
    onSuccess: async (updated) => {
      store(updated);
      await refresh();
    },
    // It may have been refused because something changed: then the page is behind.
    onError: refresh,
  });
  const dismiss = useMutation({
    mutationFn: () => api.dismissProposal(campaign.id, proposal.id),
    onSettled: refresh,
  });
  const busy = apply.isPending || dismiss.isPending;
  const open = proposal.state === "open";

  // The buttons are gone after the decision. The focus stays at the card.
  useEffect(() => {
    if (!open && document.activeElement === document.body) card.current?.focus();
  }, [open]);

  const { title, body, result } = describe(campaign, proposal);
  return (
    <section ref={card} className="proposal" aria-labelledby={heading} tabIndex={-1}>
      <h4 id={heading}>{title}</h4>
      {body}
      {open && proposal.outdated && <p className="caution">Out of date. {proposal.outdated}</p>}
      {apply.error && <Problem title="It was not applied" error={apply.error} />}
      {dismiss.error && <Problem title="It was not dismissed" error={dismiss.error} />}
      {open && !mayEdit ? (
        <p className="sub">Not decided yet. An editor can apply it.</p>
      ) : open ? (
        <div className="actions">
          {!proposal.outdated && (
            <button
              type="button"
              className="primary"
              disabled={busy || typing}
              onClick={() => apply.mutate()}
            >
              Apply
            </button>
          )}
          <button type="button" disabled={busy} onClick={() => dismiss.mutate()}>
            Dismiss
          </button>
          {proposal.expected_calls > 0 && (
            <span className="hint">{count(proposal.expected_calls, "model call")}</span>
          )}
        </div>
      ) : (
        <p>
          <State mark={proposal.state === "applied" ? "done" : "skipped"}>
            {proposal.state === "applied" ? <>Applied. {result}</> : "Dismissed"}
          </State>
        </p>
      )}
    </section>
  );
}

function describe(
  campaign: Campaign,
  { change }: Proposal,
): { title: string; body: ReactNode; result: ReactNode } {
  const labels: Partial<Record<string, string>> = BRIEF_LABELS;
  switch (change.kind) {
    case "change_brief":
      return {
        title: "Change the brief",
        body: (
          <dl>
            {change.changes.map(({ field, old_text, new_text }) => (
              <Replaced
                key={field}
                name={labels[field] ?? capital(words(field))}
                old={old_text}
                next={new_text}
              />
            ))}
          </dl>
        ),
        result: <Link to={`/campaigns/${campaign.id}/brief`}>See the brief</Link>,
      };
    case "change_fact":
      return {
        title: "Change the fact sheet",
        body: (
          <>
            <dl>
              <Replaced name={change.label} old={change.old} next={change.new} />
            </dl>
            {change.source && <p className="sub">The source stays: {change.source}</p>}
            <p>The texts keep the old value. You replace it on the page Facts.</p>
          </>
        ),
        result: <Link to={`/campaigns/${campaign.id}/facts`}>See the facts</Link>,
      };
    case "refine_text": {
      const text = change.title ?? "a text that is gone";
      const kind = campaign.content.find((item) => item.id === change.content_id)?.kind ?? "";
      return {
        title: `Change ${text}${change.part && `: ${placeLabel(kind, change.part)}`}`,
        body: (
          <>
            <p>
              The writer gets this request: <q>{change.instruction}</q>
            </p>
            <p>The result is a new version.</p>
          </>
        ),
        result: (
          <>
            The run was started.{" "}
            {change.title && (
              <Link to={`/campaigns/${campaign.id}/content/${change.content_id}`}>
                See the text
              </Link>
            )}
          </>
        ),
      };
    }
    case "generate_text":
      return {
        title: "Write from the brief",
        body: <p>A new version of: {list(change.writes)}.</p>,
        result: (
          <>
            The run was started.{" "}
            <Link to={`/campaigns/${campaign.id}/content`}>See the texts</Link>
          </>
        ),
      };
  }
}

function Replaced({ name, old, next }: { name: string; old: string; next: string }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>
        <span className="sub">Old</span> <Value value={old} as="del" />
      </dd>
      <dd>
        <span className="sub">New</span> <Value value={next} as="ins" />
      </dd>
    </div>
  );
}

function Value({ value, as: Mark }: { value: string; as: "del" | "ins" }) {
  return value ? <Mark>{value}</Mark> : <span className="sub">(empty)</span>;
}
