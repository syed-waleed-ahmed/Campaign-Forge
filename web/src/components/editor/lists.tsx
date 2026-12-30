import { ArrowDown, ArrowUp, type LucideIcon, Plus, Trash2 } from "lucide-react";
import { Fragment, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { type Items, type Lines, type Part, blankItem, has } from "../../lib/forms";
import { join, listAt, moved, ruleOf } from "../../lib/places";
import { capital, count } from "../../lib/text";
import { SendItem } from "../sending/Sending";
import { LeafField, TextField } from "./fields";
import { idOf, useForm } from "./form";
import { WithPreview } from "./previews";

/** The parts of a form, one below the other. */
export function Parts({ parts, place = "" }: { parts: Part[]; place?: string }) {
  const { data } = useForm();
  return parts.map((part, index) => {
    if (!has(data, part)) return null;
    switch (part.part) {
      case "group":
        return <Group key={index} part={part} />;
      case "row":
        return (
          <div key={index} className="row">
            {part.parts.map((leaf) => (
              <LeafField key={leaf.name} part={leaf} place={join(place, leaf.name)} />
            ))}
          </div>
        );
      case "lines":
        return <LineList key={part.name} part={part} list={join(place, part.name)} />;
      case "items":
        return <ItemList key={part.name} part={part} list={join(place, part.name)} />;
      default:
        return <LeafField key={part.name} part={part} place={join(place, part.name)} />;
    }
  });
}

function Group({ part }: { part: Extract<Part, { part: "group" }> }) {
  const [only] = part.parts;
  if (!part.label) {
    return (
      <div className="sheet">
        <div className="fields">
          <Parts parts={part.parts} />
        </div>
      </div>
    );
  }
  const id = `group-${part.label}`.replaceAll(" ", "-");
  return (
    <section className="sheet" aria-labelledby={id}>
      <h3 id={id}>{part.label}</h3>
      {only?.part === "items" ? (
        <ItemList part={only} list={only.name} within />
      ) : (
        <WithPreview preview={part.preview} place="">
          <Parts parts={part.parts} />
        </WithPreview>
      )}
    </section>
  );
}

/** What can be done with a list. The focus goes along with every change. */
function useList(list: string, one: string) {
  const form = useForm();
  const items = listAt(form.data, list);
  const rule = form.limits.fields[ruleOf(list)];
  const min = rule?.min ?? 0;
  const max = rule?.max ?? null;
  const change = (next: unknown[], removed: number | null, focus: () => void, news: string) => {
    flushSync(() =>
      form.rearrange(
        list,
        next,
        removed === null ? null : { list, index: removed, item: items[removed] },
      ),
    );
    focus();
    form.tell(news);
  };
  const name = (index: number) => `${one} ${index + 1}`;
  const title = (index: number) => capital(name(index));
  const button = (index: number, tool: string) => idOf(`${list}.${index}-${tool}`);
  return {
    data: form.data,
    items,
    min,
    max,
    name,
    title,
    button,
    problem: form.problems[list],
    order: form.order,
    removed: form.removed?.list === list ? form.removed : null,
    add: (item: unknown) =>
      change(
        [...items, item],
        null,
        () => focusInto(idOf(`${list}.${items.length}`)),
        `${title(items.length)} is added.`,
      ),
    move: (from: number, to: number) =>
      change(
        moved(items, from, to),
        null,
        () => focusFirstOf(button(to, to < from ? "up" : "down"), button(to, to < from ? "down" : "up")),
        `${title(from)} is ${name(to)} now.`,
      ),
    remove: (index: number) =>
      change(
        items.filter((_, other) => other !== index),
        index,
        () => focusFirstOf(idOf(`${list}-back`)),
        `${title(index)} is removed.`,
      ),
    putBack: (index: number, item: unknown) =>
      change(
        [...items.slice(0, index), item, ...items.slice(index)],
        null,
        () => focusFirstOf(button(index, "remove"), idOf(`${list}.${index}`)),
        `${title(index)} is back.`,
      ),
  };
}
type List = ReturnType<typeof useList>;

/** To the first field of a new item. A single text is a field itself. */
function focusInto(id: string): void {
  const item = document.getElementById(id);
  (item?.querySelector<HTMLElement>("input, select, textarea") ?? item)?.focus();
}

/** A button at the end of its way is disabled and takes no focus. */
function focusFirstOf(...ids: string[]): void {
  ids
    .map((id) => document.getElementById(id))
    .find((element) => element && !(element as HTMLButtonElement).disabled)
    ?.focus();
}

/** Texts with fields of their own. On their own each is a sheet, within a sheet a section of it. */
function ItemList({ part, list, within }: { part: Items; list: string; within?: boolean }) {
  const its = useList(list, part.one);
  const Heading = within ? "h4" : "h3";
  return (
    <ListFrame part={part} list={list} its={its} className={within ? "entries" : "sheets"}>
      {(index) => {
        const id = idOf(`${list}.${index}`);
        return (
          <div
            className={within ? "entry" : "sheet"}
            role="group"
            aria-labelledby={`${id}-title`}
            id={id}
            tabIndex={-1}
          >
            <header>
              <Heading id={`${id}-title`}>{its.title(index)}</Heading>
              <SendItem list={list} index={index} />
              <Tools its={its} index={index} sorted={part.sorted} />
            </header>
            <WithPreview preview={part.preview} place={`${list}.${index}`}>
              <Parts parts={part.parts} place={`${list}.${index}`} />
            </WithPreview>
          </div>
        );
      }}
    </ListFrame>
  );
}

/** Single texts in one frame, each with its tools beside it. */
function LineList({ part, list }: { part: Lines; list: string }) {
  const its = useList(list, part.one);
  return (
    <ListFrame part={part} list={list} its={its} className="lines" label>
      {(index) => (
        <div className="line">
          <TextField
            part={{
              part: "text",
              name: "",
              label: its.title(index),
              ...(part.rows ? { rows: part.rows } : {}),
            }}
            place={`${list}.${index}`}
            labelHidden
          />
          <Tools its={its} index={index} />
        </div>
      )}
    </ListFrame>
  );
}

function ListFrame({
  part,
  list,
  its,
  className,
  label,
  children,
}: {
  part: Items | Lines;
  list: string;
  its: List;
  className: string;
  /** The name of the list is on the page. */
  label?: boolean;
  children: (index: number) => ReactNode;
}) {
  const id = idOf(list);
  const { items, min, max, removed, problem } = its;
  const gone = removed && (
    <p className="gone">
      {its.title(removed.index)} is removed.{" "}
      <button
        type="button"
        id={`${id}-back`}
        onClick={() => its.putBack(removed.index, removed.item)}
      >
        Put it back
      </button>
    </p>
  );
  const add = () => its.add(part.part === "items" ? blankItem(part, items, its.data) : "");
  return (
    <div
      className={className}
      role="group"
      {...(label ? { "aria-labelledby": `${id}-label` } : { "aria-label": part.label })}
      aria-describedby={`${id}-count`}
      id={id}
      tabIndex={-1}
    >
      {label && (
        <p className="label" id={`${id}-label`}>
          {part.label}
        </p>
      )}
      {part.hint && <p className="hint">{part.hint}</p>}
      {items.map((_, index) => (
        // An item has no id. Its place is what it is known by until the order changes.
        <Fragment key={`${its.order} ${index}`}>
          {removed?.index === index && gone}
          {children(index)}
        </Fragment>
      ))}
      {removed?.index === items.length && gone}
      <div className="foot">
        <button type="button" disabled={max !== null && items.length >= max} onClick={add}>
          <Plus />
          Add {/^[aeiou]/i.test(part.one) ? "an" : "a"} {part.one}
        </button>
        <p id={`${id}-count`} className={problem ? "error" : "hint"}>
          {count(items.length, part.one, `${part.one.replace(/y$/, "ie")}s`)}
          {range(min, max)}
          {problem && `. ${problem}.`}
        </p>
      </div>
    </div>
  );
}

/** Also says why a button to add or to remove is off. */
function range(min: number, max: number | null): string {
  if (max === null) return min > 0 ? ` (at least ${min})` : "";
  return min > 0 ? ` (${min} to ${max})` : ` (at most ${max})`;
}

function Tools({ its, index, sorted }: { its: List; index: number; sorted?: boolean | undefined }) {
  const name = its.name(index);
  const last = its.items.length - 1;
  const move = (way: "up" | "down", Icon: LucideIcon, to: number) => (
    <button
      type="button"
      className="icon quiet"
      id={its.button(index, way)}
      title={`Move ${name} ${way}`}
      disabled={to < 0 || to > last}
      onClick={() => its.move(index, to)}
    >
      <Icon />
      <span className="hidden">{`Move ${name} ${way}`}</span>
    </button>
  );
  return (
    <div className="tools">
      {!sorted && move("up", ArrowUp, index - 1)}
      {!sorted && move("down", ArrowDown, index + 1)}
      <button
        type="button"
        className="icon quiet"
        title={`Remove ${name}`}
        id={its.button(index, "remove")}
        disabled={last < its.min}
        onClick={() => its.remove(index)}
      >
        <Trash2 />
        <span className="hidden">Remove {name}</span>
      </button>
    </div>
  );
}
