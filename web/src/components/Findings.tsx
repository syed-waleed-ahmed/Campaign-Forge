import { useId } from "react";
import type { Claim, Source } from "../api/runs";
import { basisLabel, claimCount, verdictLabel } from "../lib/runs";
import { moment } from "../lib/text";
import { Tag } from "./ui";
import "./Findings.css";

/** What a result claims, what each claim rests on, and where to read it. */
export function Findings({ claims, sources }: { claims: Claim[]; sources: Source[] }) {
  const id = useId();
  if (claims.length === 0 && sources.length === 0) return null;
  const doubts = claims.filter((claim) => verdictLabel(claim.verdict ?? "").doubt).length;
  const place = (source: string) => sources.findIndex((other) => other.id === source) + 1;
  return (
    <div className="findings">
      {claims.length > 0 && (
        <details open={doubts > 0}>
          <summary>
            {claimCount(claims)}{" "}
            {doubts > 0 && <Tag kind="warning">{doubts} to check</Tag>}
          </summary>
          <ul className="claims">
            {claims.map((claim, index) => {
              const verdict = claim.verdict ? verdictLabel(claim.verdict) : null;
              const cited = claim.source_ids.map(place).filter((number) => number > 0);
              return (
                <li key={index}>
                  <div>
                    <p>{claim.statement}</p>
                    {claim.note && <p className="sub">{claim.note}</p>}
                  </div>
                  <p>
                    <Tag>{basisLabel(claim.basis)}</Tag>{" "}
                    {verdict && (
                      <Tag {...(verdict.doubt ? { kind: "warning" } : {})}>{verdict.label}</Tag>
                    )}{" "}
                    {cited.map((number) => (
                      <a key={number} href={`#${id}-source-${number}`}>
                        Source {number}
                      </a>
                    ))}
                  </p>
                </li>
              );
            })}
          </ul>
        </details>
      )}
      {sources.length > 0 && (
        <div>
          <h3>Sources</h3>
          <ol className="sources">
            {sources.map((source, index) => (
              <li key={source.id} id={`${id}-source-${index + 1}`} tabIndex={-1}>
                {source.url ? (
                  <a href={source.url} target="_blank" rel="noreferrer">
                    {source.title || source.url}
                  </a>
                ) : (
                  <strong>{source.title || source.source}</strong>
                )}
                <p className="sub">
                  {source.title && `${source.source}, `}read {moment(source.retrieved_at)}
                </p>
                <details>
                  <summary>What it says</summary>
                  <blockquote>{source.excerpt}</blockquote>
                </details>
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}
