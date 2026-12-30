import type { ReactNode } from "react";
import type { Metric } from "../api/results";
import {
  CHANNEL_METRICS,
  METRICS,
  type Numbers,
  SITE_METRICS,
  hasSome,
  metricText,
} from "../lib/metrics";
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

/** The numbers of channels, days or texts. A kind of number that no row has gets no columns. */
export function MetricsTable({
  label,
  first,
  rows,
  total,
}: {
  label: string;
  /** What the rows are, for the heading of the first column. */
  first: string;
  rows: { key: string; name: ReactNode; metrics: Numbers }[];
  total?: Numbers | null;
}) {
  const numbers = [...rows.map((row) => row.metrics), ...(total ? [total] : [])];
  const site = hasSome(numbers, SITE_METRICS);
  const shown: Metric[] = [
    ...(site && !hasSome(numbers, CHANNEL_METRICS) ? [] : CHANNEL_METRICS),
    ...(site ? SITE_METRICS : []),
  ];
  return (
    <Wide label={label}>
      <table className="metrics">
        <thead>
          <tr>
            <th scope="col">{first}</th>
            {shown.map((metric) => (
              <th key={metric} scope="col">
                {METRICS[metric].label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <Row key={row.key} name={row.name} shown={shown} metrics={row.metrics} />
          ))}
        </tbody>
        {total && (
          <tfoot>
            <Row name={total.name} shown={shown} metrics={total} />
          </tfoot>
        )}
      </table>
    </Wide>
  );
}

function Row({ name, shown, metrics }: { name: ReactNode; shown: Metric[]; metrics: Numbers }) {
  return (
    <tr>
      <th scope="row">{name}</th>
      {shown.map((metric) => {
        const value = metrics[metric] ?? null;
        return (
          <td key={metric}>
            <Value>{value === null ? null : metricText(metric, value)}</Value>
          </td>
        );
      })}
    </tr>
  );
}
