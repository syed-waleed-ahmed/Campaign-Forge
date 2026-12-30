import type { Comparison, FieldChange, Version } from "../api/client";
import { placeLabel } from "../lib/forms";
import { count, originLabel } from "../lib/text";
import { Tag } from "./ui";

/** Which two versions to compare. */
export function ComparePicker({
  versions,
  old,
  newer,
  onChange,
}: {
  versions: Version[];
  old: number;
  newer: number;
  onChange: (old: number, newer: number) => void;
}) {
  const options = versions.map((version) => (
    <option key={version.number} value={version.number}>
      Version {version.number}: {originLabel(version)}
    </option>
  ));
  return (
    <div className="picker">
      <label>
        From{" "}
        <select value={old} onChange={(event) => onChange(Number(event.target.value), newer)}>
          {options}
        </select>
      </label>
      <label>
        to{" "}
        <select value={newer} onChange={(event) => onChange(old, Number(event.target.value))}>
          {options}
        </select>
      </label>
    </div>
  );
}

export function CompareView({ kind, comparison }: { kind: string; comparison: Comparison }) {
  const { changes, same } = comparison;
  if (changes.length === 0) {
    return <p className="empty">These two versions have the same text.</p>;
  }
  return (
    <>
      <p className="hint">
        <del>Red and struck through</del> was removed, <ins>green and underlined</ins> was added.{" "}
        {count(changes.length, "field has", "fields have")} changed, {same} {same === 1 ? "is" : "are"}{" "}
        the same.
      </p>
      <ul className="changes panel">
        {changes.map((change) => (
          <Change key={`${change.path} ${change.change}`} kind={kind} change={change} />
        ))}
      </ul>
    </>
  );
}

export function Change({ kind, change }: { kind: string; change: FieldChange }) {
  return (
    <li>
      <h3>
        {placeLabel(kind, change.path)}{" "}
        {change.change !== "changed" && <Tag>{change.change === "added" ? "New" : "Removed"}</Tag>}
      </h3>
      <p className="diff">
        {change.segments.map(({ op, text }, index) =>
          op === "removed" ? (
            <del key={index}>{text}</del>
          ) : op === "added" ? (
            <ins key={index}>{text}</ins>
          ) : (
            text
          ),
        )}
      </p>
    </li>
  );
}
