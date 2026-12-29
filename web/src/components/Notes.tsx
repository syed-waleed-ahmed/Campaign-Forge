import type { Note } from "../api/client";
import { NoteAction } from "./NoteAction";

/**
 * What to look at before the text is published. It is advice: nothing here blocks a save.
 *
 * `label` names a place. `open` goes to the field, on a page where the text is edited. The
 * reason is at the field then, and not here again.
 */
export function Notes({
  notes,
  label,
  open,
}: {
  notes: Note[];
  label: (place: string) => string;
  open?: (place: string) => void;
}) {
  if (notes.length === 0) return null;
  return (
    <section className="notes" aria-labelledby="notes">
      <h2 id="notes">To check ({notes.length})</h2>
      <ul>
        {[...new Set(notes.map((note) => note.path))].map((place) => (
          <li key={place}>
            {open ? (
              <button type="button" className="link" onClick={() => open(place)}>
                {label(place)}
              </button>
            ) : (
              <strong>{label(place)}</strong>
            )}
            {notes
              .filter((note) => note.path === place)
              .map((note) => (
                <span key={keyOf(note)}>
                  <q>{note.quote}</q>{" "}
                  {!open && (
                    <>
                      {note.message}
                      <NoteAction note={note} />
                    </>
                  )}
                </span>
              ))}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The notes on one field, below it. */
export function FieldNotes({ notes }: { notes: Note[] }) {
  return (
    <ul className="fieldnotes">
      {notes.map((note) => (
        <li key={keyOf(note)}>
          <q>{note.quote}</q> {note.message}
          <NoteAction note={note} />
        </li>
      ))}
    </ul>
  );
}

function keyOf(note: Note): string {
  return `${note.path} ${note.source} ${note.quote}`;
}
