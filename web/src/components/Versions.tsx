import { Link } from "react-router";
import type { Version } from "../api/client";
import { originLabel } from "../lib/text";
import { When } from "./ui";

/** Every version of a text, newest first. None of them can be changed or lost. */
export function Versions({ versions, shown }: { versions: Version[]; shown: number }) {
  const newest = versions[0]?.number;
  return (
    <aside className="versions" aria-labelledby="versions">
      <h2 id="versions">Versions</h2>
      <ol reversed>
        {versions.map((version) => (
          <li key={version.number}>
            <Link
              className="open"
              to={version.number === newest ? "?" : `?version=${version.number}`}
              aria-current={version.number === shown ? "true" : undefined}
            >
              Version {version.number}
            </Link>
            <span className="sub">
              {originLabel(version)}, <When at={version.created_at} />
            </span>
            {version.note && <span className="note">{version.note}</span>}
          </li>
        ))}
      </ol>
      {versions.length > 1 && newest !== undefined && (
        <Link to={`?compare=${shown === newest ? newest - 1 : shown}`}>
          Compare version {shown === newest ? newest - 1 : shown} with {newest}
        </Link>
      )}
    </aside>
  );
}
