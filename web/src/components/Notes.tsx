import type { Note } from "../api/client";
import { fieldLabel } from "../lib/text";
import { NoteAction } from "./NoteAction";

/** What to look at before the text is published. It is advice: nothing here blocks a save. */
export function Notes({ notes }: { notes: Note[] }) {
  if (notes.length === 0) return null;
  return (
    <section className="notes" aria-labelledby="notes">
      <h2 id="notes">To check ({notes.length})</h2>
      <ul>
        {notes.map((note) => (
          <li key={`${note.path} ${note.source} ${note.quote}`}>
            <strong>{fieldLabel(note.path)}</strong>
            <q>{note.quote}</q>
            <span>{note.message}</span>
            <NoteAction note={note} />
          </li>
        ))}
      </ul>
    </section>
  );
}
