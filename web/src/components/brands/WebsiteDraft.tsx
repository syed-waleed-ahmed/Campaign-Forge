import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { type BrandDraft, type BrandProfile, brandsApi } from "../../api/brands";
import { Confirm, Field, Notice, Problem } from "../ui";

/** Fills the form of a new brand from its website. Only the person who reads it can save it. */
export function WebsiteDraft({
  empty,
  onDraft,
}: {
  /** Nothing has been typed that a draft would replace. */
  empty: boolean;
  onDraft: (profile: BrandProfile) => void;
}) {
  const [url, setUrl] = useState("");
  const [asking, setAsking] = useState<BrandDraft | null>(null);
  const [taken, setTaken] = useState<BrandDraft | null>(null);
  const take = (draft: BrandDraft) => {
    setAsking(null);
    if (!draft.profile) return;
    onDraft(draft.profile);
    setTaken(draft);
  };
  const read = useMutation({
    mutationFn: brandsApi.draft,
    onMutate: () => setTaken(null),
    onSuccess: (draft) => {
      if (!draft.profile) return;
      if (empty) take(draft);
      else setAsking(draft);
    },
  });
  const failed = read.data?.profile === null ? read.data.problem : null;
  return (
    <section className="website" aria-labelledby="website">
      <h2 id="website">Start from a website</h2>
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          if (url.trim()) read.mutate(url.trim());
        }}
      >
        <Field
          label="Address"
          hint="One public page of the brand. A model writes a draft from its text, with one call."
          type="url"
          inputMode="url"
          placeholder="https://"
          max={2000}
          value={url}
          onText={setUrl}
        />
        <button type="submit" disabled={read.isPending || !url.trim()}>
          {read.isPending ? "Reading..." : "Write a draft"}
        </button>
      </form>
      {read.error && <Problem title="There is no draft" error={read.error} />}
      {failed && (
        <Notice kind="error" title="There is no draft">
          {failed}
        </Notice>
      )}
      {taken && (
        <Notice title="The form below is a draft. Nothing is saved yet.">
          {taken.simulated
            ? "Simulated: the offline demo wrote it and read no page."
            : `A model wrote it from ${taken.source ?? "the page"}${taken.cut && ` (${taken.cut})`}. Check every field, then save the brand.`}
        </Notice>
      )}
      {asking && (
        <Confirm
          title="Replace what you typed?"
          confirm="Use the draft"
          cancel="Keep mine"
          onCancel={() => setAsking(null)}
          onConfirm={() => take(asking)}
        >
          The draft from the website fills every field of the form.
        </Confirm>
      )}
    </section>
  );
}
