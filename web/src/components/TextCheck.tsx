import type { Content } from "../api/client";
import { fieldLabel, list } from "../lib/text";
import "./text-check.css";

/** What code can say about a text beside its notes: what it did not check, and which key
 * messages of the brief it found. */
export function TextCheck({
  content: { word_rules: rules, key_messages: messages },
  label = fieldLabel,
}: {
  content: Content;
  /** The name of a place in the text. */
  label?: (place: string) => string;
}) {
  return (
    <>
      {rules.message && (
        <section className="notes" aria-labelledby="unchecked">
          <h2 id="unchecked">
            {rules.state === "on" ? "Claims only partly checked" : "Claims not checked"}
          </h2>
          <p>{rules.message}</p>
        </section>
      )}
      {messages.length > 0 && (
        <section className="messages" aria-labelledby="messages">
          <h2 id="messages">Key messages</h2>
          <ul>
            {messages.map(({ text, places }) => (
              <li key={text}>
                <q>{text}</q>
                {places.length > 0 ? (
                  <span>Word for word in: {list(places.map(label))}.</span>
                ) : (
                  <span>Not found word for word. Check whether the text says it another way.</span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
