import { useMutation } from "@tanstack/react-query";
import { type SubmitEvent, useState } from "react";
import { Link } from "react-router";
import { type Campaign, api, isConflict } from "../api/client";
import { useRefresh } from "../api/facts";
import { useStoreCampaign } from "../api/queries";
import { Field, Problem } from "./ui";

/** The first and the last day of a campaign. Both can be left out. */
export function DatesForm({
  campaign,
  tell,
}: {
  campaign: Campaign;
  tell: (news: string) => void;
}) {
  const store = useStoreCampaign();
  const refresh = useRefresh(campaign.id);
  const { start, end } = campaign.dates;
  const [typed, setTyped] = useState<{ start?: string; end?: string }>({});
  const first = typed.start ?? start ?? "";
  const last = typed.end ?? end ?? "";
  const changed = first !== (start ?? "") || last !== (end ?? "");
  const reversed = first !== "" && last !== "" && last < first;
  const save = useMutation({
    mutationFn: () =>
      api.update(campaign.id, {
        revision: campaign.revision,
        dates: { start: first || null, end: last || null },
      }),
    onSuccess: (saved) => {
      store(saved);
      refresh();
      setTyped({});
      tell("The dates are saved.");
    },
    // The campaign that comes back has the revision for the next try.
    onError: (error) => {
      if (isConflict(error)) refresh();
    },
  });
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    if (changed && !reversed && !save.isPending) save.mutate();
  };
  return (
    <form className="dates panel" aria-labelledby="dates" onSubmit={submit} noValidate>
      <h2 id="dates">Campaign dates</h2>
      <div className="cells">
        <Field
          type="date"
          label="First day"
          value={first}
          onText={(value) => setTyped({ ...typed, start: value })}
        />
        <Field
          type="date"
          label="Last day"
          value={last}
          error={reversed ? "This is before the first day" : undefined}
          onText={(value) => setTyped({ ...typed, end: value })}
        />
      </div>
      <p className="hint caution" aria-live="polite">
        {!changed && campaign.duration_problem && (
          <>
            {campaign.duration_problem}{" "}
            <Link to={`/campaigns/${campaign.id}/brief`}>Open the brief</Link>
          </>
        )}
      </p>
      {changed && (
        <button type="submit" disabled={save.isPending || reversed}>
          {save.isPending ? "Saving..." : "Save the dates"}
        </button>
      )}
      {save.error && <Problem title="The dates were not saved" error={save.error} />}
    </form>
  );
}
