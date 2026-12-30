import { useMutation } from "@tanstack/react-query";
import { useRef } from "react";
import { useParams } from "react-router";
import type { Note } from "../api/client";
import { factsApi, useStoreText } from "../api/facts";
import { useMay } from "../lib/may";
import { focusOn } from "./editor/form";

const RIGHT: Partial<Record<Note["source"], string>> = {
  placeholder: "This is a field",
  property: "This property is right",
};

/**
 * What a person can say about a note: that its words are right. For any place where a note is
 * shown on the page of a text, whose address says which text it is.
 */
export function NoteAction({ note }: { note: Note }) {
  const { id = "", itemId = "" } = useParams();
  const store = useStoreText(id);
  const button = useRef<HTMLButtonElement>(null);
  const mayEdit = useMay("edit");
  const accept = useMutation({
    mutationFn: () => factsApi.accept(id, itemId, note.quote),
    onSuccess: (content) => {
      store(content);
      // The note goes, and the button with it. Whoever used it goes on in the field.
      const focused = document.activeElement;
      if (focused === button.current || focused === document.body) focusOn(note.path);
    },
  });
  if (!note.can_accept || !mayEdit) return null;
  return (
    <>
      {" "}
      <button
        ref={button}
        type="button"
        className="link"
        disabled={accept.isPending}
        onClick={() => accept.mutate()}
      >
        {RIGHT[note.source] ?? "This figure is right"}{" "}
        <span className="hidden">{note.quote}</span>
      </button>
      {accept.error && (
        <span className="error" role="alert">
          {accept.error.message}
        </span>
      )}
    </>
  );
}
