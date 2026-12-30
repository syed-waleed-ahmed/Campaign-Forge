import { useState } from "react";
import type { Limits } from "../../api/client";
import type { Part } from "../../lib/forms";
import { type Problems, findProblems } from "../../lib/limits";
import { type Data, put } from "../../lib/places";
import "./editor.css";
import { Form, type Removed } from "./form";
import { Parts } from "./lists";

/** The fields of a text that is not in a campaign yet: the result of a step that waits. */
export function TextForm({
  parts,
  limits,
  lang,
  saved,
  data,
  problems,
  tried,
  onChange,
}: {
  parts: Part[];
  limits: Limits;
  /** The language of what people will read. */
  lang: string | undefined;
  saved: Data;
  data: Data;
  /** What the server said. */
  problems: Problems;
  tried: boolean;
  onChange: (data: Data, place: string) => void;
}) {
  const [removed, setRemoved] = useState<Removed | null>(null);
  const [order, setOrder] = useState(0);
  const [news, tell] = useState("");
  const change = (place: string, value: unknown) => onChange(put(data, place, value), place);
  return (
    <div className="editor">
      <p className="hidden" role="status">
        {news}
      </p>
      <Form
        value={{
          data,
          saved,
          limits,
          lang,
          from: undefined,
          problems: { ...problems, ...findProblems(data, limits) },
          notes: [],
          tried,
          channels: [],
          removed,
          order,
          change,
          rearrange: (list, items, gone) => {
            change(list, items);
            setRemoved(gone);
            setOrder((current) => current + 1);
          },
          tell,
        }}
      >
        <Parts parts={parts} />
      </Form>
    </div>
  );
}
