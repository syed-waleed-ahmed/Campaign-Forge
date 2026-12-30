import { createContext, useContext } from "react";
import type { Limits, Note } from "../../api/client";
import { type Problems, caseOf } from "../../lib/limits";
import { type Data, join } from "../../lib/places";

/** An item that was taken out of a list and can go back to its place. */
export interface Removed {
  list: string;
  index: number;
  item: unknown;
}

/** What every part of a form needs to know about the text it is a part of. */
export interface FormState {
  data: Data;
  /** The text as it was saved. */
  saved: Data;
  limits: Limits;
  /** The language that the brief asked for. */
  lang: string | undefined;
  /** The brand, or the product: whom people see as the sender. */
  from: string | undefined;
  problems: Problems;
  notes: Note[];
  /** Someone tried to save, so every gap is an error now. */
  tried: boolean;
  /** The channels of the campaign that fit this text, to choose a platform from. */
  channels: string[];
  removed: Removed | null;
  /** Changes with every new order of a list. What an item had in mind belongs to another now. */
  order: number;
  /** A field was changed. */
  change: (place: string, value: unknown) => void;
  /** The items of a list were added, moved or taken out. */
  rearrange: (list: string, items: unknown[], removed: Removed | null) => void;
  /** Says what has happened to someone who does not see it. */
  tell: (news: string) => void;
}

export const Form = createContext<FormState | null>(null);

export function useForm(): FormState {
  const form = useContext(Form);
  if (!form) throw new Error("A field stands outside of its form.");
  return form;
}

/** What the server knows about the platform or the format of the item at `place`. */
export function useCase(place: string) {
  const form = useForm();
  return caseOf(form.limits, form.data, join(place, "any"));
}

/** The id of what stands on the page for a place. There is one form on a page. */
export function idOf(place: string): string {
  return `at-${place}`;
}

/** The place of an element with such an id. */
export function placeOf(element: Element | null): string {
  const start = idOf("");
  return element?.id.startsWith(start) ? element.id.slice(start.length) : "";
}

/** What is said about a field, also when it is about one word of a list in that field. */
export function atField<T extends { path: string }>(all: T[], place: string): T[] {
  return all.filter(({ path }) => path === place || path.startsWith(`${place}.`));
}

/** Takes the user to a field, or to the smallest part of the form around the place. */
export function focusOn(place: string, options?: FocusOptions): void {
  for (let around = place; around; around = around.replace(/\.?[^.]+$/, "")) {
    const found = document.getElementById(idOf(around));
    if (found) {
      found.focus(options);
      return;
    }
  }
}

/** Takes the user to the first of these places on the page. */
export function focusFirst(places: string[]): void {
  const [first] = places
    .flatMap((place) => document.getElementById(idOf(place)) ?? [])
    .sort((a, b) =>
      a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_PRECEDING ? 1 : -1,
    );
  first?.focus();
}
