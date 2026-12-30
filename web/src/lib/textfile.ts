import { SOURCE_LIMITS } from "../api/limits";
import { count } from "./text";

/** A character has up to four bytes. What is far bigger is no text that somebody shortens here. */
const MOST_BYTES = SOURCE_LIMITS.text * 4 * 5;

/**
 * The words of a .txt or .md file, read in the browser. A text that is a little too long is
 * given back whole, so that the person decides what to leave out.
 *
 * Throws an error with a message for the person if the file is no text.
 */
export async function readTextFile(file: File): Promise<string> {
  if (file.size > MOST_BYTES) {
    throw new Error(
      `${file.name} is too big: ${count(SOURCE_LIMITS.text, "character")} fit. ` +
        "Copy the part that matters into the text.",
    );
  }
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
  } catch {
    throw new Error(noText(file.name));
  }
  if (text.includes("\0")) throw new Error(noText(file.name));
  text = text.replaceAll(/\r\n?/g, "\n").trim();
  if (!text) throw new Error(`${file.name} has no text.`);
  return text;
}

const noText = (name: string) =>
  `${name} is not a text file in UTF-8. Save it as one, or copy its text.`;

/** "Interview with Anna" for "Interview with Anna.md" */
export function titleOf(file: File): string {
  return file.name.replace(/\.[^.]+$/, "").trim();
}
