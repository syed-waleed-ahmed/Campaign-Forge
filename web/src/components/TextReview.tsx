import { useMutation } from "@tanstack/react-query";
import { type RefObject, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import type { Content } from "../api/client";
import { factsApi, useStoreText } from "../api/facts";
import { launchApi } from "../api/launch";
import { useMay } from "../lib/may";
import { older, settingNames } from "../lib/text";
import { Problem, State, When } from "./ui";
import "./text-review.css";

type Accepted = Content["accepted"];

/** What a person decided about a text: whether it is approved, and which notes are wrong. */
export function TextReview({
  campaign,
  content,
  unsaved,
}: {
  campaign: string;
  content: Content;
  /** The page holds changes that this version does not have. */
  unsaved: boolean;
}) {
  const store = useStoreText(campaign);
  const mayEdit = useMay("edit");
  const mayApprove = useMay("approve");
  const heading = useRef<HTMLHeadingElement>(null);
  const news = useAcceptedNews(content.accepted, heading);
  const approve = useMutation({
    mutationFn: (approved: boolean) =>
      approved
        ? launchApi.approve(campaign, content.id, content.version.number)
        : launchApi.withdraw(campaign, content.id, content.version.number),
    onSuccess: store,
  });
  // The button that did it is gone, as soon as this page shows the answer. The focus stays near.
  const decided =
    approve.data?.review === content.review &&
    approve.data.version.number === content.version.number;
  useEffect(() => {
    if (decided && document.activeElement === document.body) heading.current?.focus();
  }, [decided]);
  const undo = useMutation({
    mutationFn: (id: string) => factsApi.undoAccept(campaign, content.id, id),
    onSuccess: store,
  });
  // Nobody publishes this text.
  if (content.review === null) return null;
  const { number } = content.version;
  const newest = number === content.newest_version;
  const approved = content.review === "approved";
  const current = approved && !content.outdated;
  return (
    <section className="review" aria-labelledby="review">
      <h2 id="review" ref={heading} tabIndex={-1}>
        Approval
      </h2>
      <p role="status">
        <State mark={current ? "done" : approved ? "warning" : "open"}>
          Version {number} is {approved ? "approved" : "not approved"}
          {approved && !current && `, for ${older(content.outdated_by)}`}
        </State>
      </p>
      {approved && content.approved_at && (
        <p className="sub">
          {content.approved_by && `By ${content.approved_by}, `}
          <When at={content.approved_at} />
        </p>
      )}
      {newest && content.outdated && (
        <p className="sub caution">
          {settingNames(content.outdated_by)} changed after this text was written.
          {mayApprove && " Approve it if it is still right."}
        </p>
      )}
      {content.critic && !content.critic.passed && <CriticDoubts critic={content.critic} />}
      {mayApprove && newest && unsaved && !current && (
        <p className="sub">Save your changes first, then approve the new version.</p>
      )}
      {!mayApprove && newest && !current && (
        <p className="sub">An approver has to approve this.</p>
      )}
      {mayApprove && newest && (
        <div className="actions">
          {!unsaved && !current && (
            <button
              type="button"
              className="primary"
              disabled={approve.isPending}
              onClick={() => approve.mutate(true)}
            >
              Approve version {number}
            </button>
          )}
          {approved && (
            <button
              type="button"
              disabled={approve.isPending}
              onClick={() => approve.mutate(false)}
            >
              Take the approval back
            </button>
          )}
        </div>
      )}
      {approve.error && <Problem title="The approval was not changed" error={approve.error} />}

      <p className="hidden" role="status">
        {news}
      </p>
      {content.accepted.length > 0 && (
        <>
          <h3>Marked as right</h3>
          <ul>
            {content.accepted.map((mark) => (
              <li key={mark.id}>
                <span>
                  <q>{mark.quote}</q>
                  {mark.everywhere && <span className="sub"> in every text</span>}
                </span>
                {mayEdit && (
                  <button
                    type="button"
                    disabled={undo.isPending}
                    onClick={() => undo.mutate(mark.id)}
                  >
                    Undo <span className="hidden">{mark.quote}</span>
                  </button>
                )}
              </li>
            ))}
          </ul>
        </>
      )}
      {undo.error && <Problem title="The mark was not removed" error={undo.error} />}
    </section>
  );
}

/**
 * The critic of the run gave this version a score below its limit. It is a model, so this is
 * advice and the person decides, but they have to know it where they decide.
 */
function CriticDoubts({ critic }: { critic: NonNullable<Content["critic"]> }) {
  const { score, threshold, run_id: run, step_id: step } = critic;
  return (
    <p className="sub caution">
      {score !== null && threshold !== null
        ? `The critic of the run gave this version ${score.toFixed(2)}, below its limit of ${threshold.toFixed(2)}.`
        : "The critic of the run gave this version a score below its limit."}{" "}
      {run !== null && step !== null && (
        <Link to={`/runs/${encodeURIComponent(run)}/steps/${encodeURIComponent(step)}`}>
          Read its review
        </Link>
      )}
    </p>
  );
}

/**
 * Says that a mark was set or taken back. Its button is gone then, so the focus goes to the
 * heading of the list and not back to the top of the page.
 */
function useAcceptedNews(
  accepted: Accepted,
  heading: RefObject<HTMLHeadingElement | null>,
): string {
  const [last, setLast] = useState(accepted);
  const [news, setNews] = useState("");
  if (last !== accepted) {
    const added = accepted.find((mark) => !last.some(({ id }) => id === mark.id));
    const removed = last.find((mark) => !accepted.some(({ id }) => id === mark.id));
    setLast(accepted);
    if (added) setNews(`${added.quote} is marked as right.`);
    else if (removed) setNews(`${removed.quote} is noted again.`);
  }
  useEffect(() => {
    if (news && document.activeElement === document.body) heading.current?.focus();
  }, [news, heading]);
  return news;
}
