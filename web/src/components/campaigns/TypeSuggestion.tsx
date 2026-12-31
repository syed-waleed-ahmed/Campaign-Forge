import { useMutation } from "@tanstack/react-query";
import type { BriefDraft, CampaignType } from "../../api/client";
import { useSession } from "../../api/queries";
import { type TypeSuggestion as Suggestion, suggestType } from "../../api/type-advice";
import { useMay } from "../../lib/may";
import { duration, list } from "../../lib/text";
import { Notice, Problem } from "../ui";
import "./type-suggestion.css";

/** A type, and the optional steps that it leaves out. */
interface Choice {
  workflow: string;
  skip_steps: string[];
}

/**
 * Asks a model which type fits the brief, once somebody wants to know. It is advice: only
 * "Use this" changes the type.
 */
export function TypeSuggestion({
  brief,
  complete,
  types,
  choice,
  onUse,
}: {
  brief: BriefDraft;
  /** The brief has everything that a plan needs. */
  complete: boolean;
  types: CampaignType[];
  choice: Choice;
  onUse: (choice: Choice) => void;
}) {
  const session = useSession();
  const mayEdit = useMay("edit");
  const ask = useMutation({ mutationFn: suggestType });
  // The offline demo does not read the brief, so it has nothing to say about it.
  if (!mayEdit || !session.data || session.data.simulated) return null;
  // What was said about an earlier brief is no advice about this one.
  const current = JSON.stringify(ask.variables) === JSON.stringify(brief);
  const old = ask.variables !== undefined && !ask.isPending && !current;
  const again = () => ask.mutate(brief);
  return (
    <div className="type-suggestion">
      <div className="actions">
        <button type="button" disabled={ask.isPending || !complete} onClick={again}>
          {ask.isPending ? "Reading the brief..." : "Suggest a type"}
        </button>
        <span className="hint">
          {!complete
            ? "A model can suggest one when the brief is complete."
            : old
              ? "The brief has changed since the last suggestion. A new one is usually one call."
              : "A model reads the brief. That is usually one call, and a second one if its first answer cannot be read."}
        </span>
      </div>
      {current && ask.error && (
        <Problem title="There is no suggestion" error={ask.error} retry={again} />
      )}
      {current && ask.data && (
        <Answer suggestion={ask.data} types={types} choice={choice} onUse={onUse} retry={again} />
      )}
    </div>
  );
}

function Answer({
  suggestion: { workflow, leave_out, reason, problem, retry_after },
  types,
  choice,
  onUse,
  retry,
}: {
  suggestion: Suggestion;
  types: CampaignType[];
  choice: Choice;
  onUse: (choice: Choice) => void;
  retry: () => void;
}) {
  const type = types.find(({ id }) => id === workflow);
  if (!type) {
    return (
      <Notice
        kind="warning"
        title="There is no suggestion"
        actions={
          <button type="button" onClick={retry}>
            Try again
          </button>
        }
      >
        {problem}
        {retry_after !== null && ` The provider asks to wait ${duration(retry_after)}.`}
      </Notice>
    );
  }
  const left = leave_out.map((step) => step.id);
  const same = choice.workflow === type.id;
  const used = same && left.every((step) => choice.skip_steps.includes(step));
  const use = () => {
    // What was left out of the same type by hand stays out.
    const skip_steps = same ? [...new Set([...choice.skip_steps, ...left])] : left;
    onUse({ workflow: type.id, skip_steps });
    // This button is gone then, and the field says what is chosen now.
    document.getElementById("type")?.focus();
  };
  return (
    <Notice
      title={`Suggested: ${type.name}`}
      actions={
        !used && (
          <button type="button" onClick={use}>
            Use this
          </button>
        )
      }
    >
      {/* A model wrote it, so it is shown as text and never as markup. */}
      <p>{reason || "The model gave no reason."}</p>
      {leave_out.length > 0 && (
        <p>
          Without these steps: {list(leave_out.map((step) => step.name))}. You can change that in
          the plan.
        </p>
      )}
      {used && <p>This is the type that you have chosen.</p>}
    </Notice>
  );
}
