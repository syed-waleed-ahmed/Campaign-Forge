import { Search as Lens } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { CampaignType } from "../../api/client";
import { SORTS, type Sort, type TableQuery } from "../../api/manage";

const PAUSE_MS = 250;
/** In the order in which a campaign goes through them. */
const STATUSES: Record<Exclude<TableQuery["status"], "">, string> = {
  draft: "Draft",
  planned: "Planned",
  active: "Active",
  completed: "Completed",
  archived: "Archived",
};

/** Search, filters and order. The address has them, so they survive a reload and "back". */
export function Filters({
  query,
  types,
  onChange,
}: {
  query: TableQuery;
  types: CampaignType[];
  /** `typing`: one of many changes in a row, which should not all be steps for "back". */
  onChange: (part: Partial<TableQuery>, typing?: boolean) => void;
}) {
  return (
    <search className="filters">
      <Search value={query.search} onSearch={(search) => onChange({ search }, true)} />
      <div className="field">
        <label htmlFor="status" className="hidden">
          Status
        </label>
        <select
          id="status"
          value={query.status}
          onChange={(event) => onChange({ status: event.target.value as TableQuery["status"] })}
        >
          <option value="">Any status</option>
          {Object.entries(STATUSES).map(([status, label]) => (
            <option key={status} value={status}>
              {label}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="type" className="hidden">
          Type
        </label>
        <select
          id="type"
          value={query.type}
          onChange={(event) => onChange({ type: event.target.value })}
        >
          <option value="">Any type</option>
          {types.map((type) => (
            <option key={type.id} value={type.id}>
              {type.name}
            </option>
          ))}
        </select>
      </div>
      <div className="field sort">
        <label htmlFor="sort">Sort by</label>
        <select
          id="sort"
          value={query.sort}
          onChange={(event) => onChange({ sort: event.target.value as Sort })}
        >
          {Object.entries(SORTS).map(([sort, label]) => (
            <option key={sort} value={sort}>
              {label}
            </option>
          ))}
        </select>
      </div>
    </search>
  );
}

/** Searches after a short pause in the typing. */
function Search({ value, onSearch }: { value: string; onSearch: (text: string) => void }) {
  const [text, setText] = useState(value);
  // What this field sent last. Any other value came from the address, for example with "back".
  // The address follows a moment later, so only a value that is new is compared.
  const [sent, setSent] = useState(value);
  const [seen, setSeen] = useState(value);
  if (value !== seen) {
    setSeen(value);
    if (value !== sent) {
      setSent(value);
      setText(value);
    }
  }
  const send = useRef(onSearch);
  useEffect(() => {
    send.current = onSearch;
  });
  useEffect(() => {
    const wanted = text.trim();
    if (wanted === sent) return;
    const timer = setTimeout(() => {
      setSent(wanted);
      send.current(wanted);
    }, PAUSE_MS);
    return () => clearTimeout(timer);
  }, [text, sent]);
  return (
    <div className="field search">
      <label htmlFor="search" className="hidden">
        Search name or product
      </label>
      <Lens />
      <input
        id="search"
        type="search"
        placeholder="Search name or product"
        value={text}
        maxLength={200}
        onChange={(event) => setText(event.target.value)}
      />
    </div>
  );
}
