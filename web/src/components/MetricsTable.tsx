import type { ReactNode } from "react";
import type { Metrics } from "../api/results";
import { METRICS, METRIC_NAMES, metricText } from "../lib/metrics";
import "./MetricsTable.css";

/** A number, or a dash that is read as "no data". A dash is never 0. */
export function Value({ children }: { children: string | null }) {
  return children === null ? (
    <>
      <span aria-hidden="true">-</span>
      <span className="hidden">no data</span>
    </>
  ) : (
    children
  );
}

/** A table that is wider than a phone: it moves inside its frame, also with the arrow keys. */
export function Wide({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="wide" role="region" aria-label={label} tabIndex={0}>
      {children}
    </div>
  );
}

export function MetricsTable({
  label,
  first,
  rows,
  total,
}: {
  label: string;
  /** What the rows are, for the heading of the first column. */
  first: string;
  rows: { key: string; name: ReactNode; metrics: Metrics }[];
  total?: Metrics | null;
}) {
  return (
    <Wide label={label}>
      <table className="metrics">
        <thead>
          <tr>
            <th scope="col">{first}</th>
            {METRIC_NAMES.map((metric) => (
              <th key={metric} scope="col">
                {METRICS[metric].label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <Row key={row.key} name={row.name} metrics={row.metrics} />
          ))}
        </tbody>
        {total && (
          <tfoot>
            <Row name={total.name} metrics={total} />
          </tfoot>
        )}
      </table>
    </Wide>
  );
}

function Row({ name, metrics }: { name: ReactNode; metrics: Metrics }) {
  return (
    <tr>
      <th scope="row">{name}</th>
      {METRIC_NAMES.map((metric) => {
        const value = metrics[metric];
        return (
          <td key={metric}>
            <Value>{value === null ? null : metricText(metric, value)}</Value>
          </td>
        );
      })}
    </tr>
  );
}
