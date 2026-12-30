import { expect, it } from "vitest";
import type { Limits } from "../api/client";
import { TEXTS } from "../test-content";
import {
  BLANK,
  bytesOf,
  cutAt,
  findProblems,
  lengthOf,
  paragraphs,
  readProblems,
  roomAt,
} from "./limits";
import { type Data, put } from "./places";

function textOf(kind: string): { data: Data; limits: Limits } {
  const text = TEXTS[kind];
  if (!text) throw new Error(kind);
  return text;
}

it.each(Object.keys(TEXTS))("accepts a text that the server accepted: %s", (kind) => {
  const { data, limits } = textOf(kind);
  expect(findProblems(data, limits)).toEqual({});
});

it("finds what the server would refuse, at its field", () => {
  const { data, limits } = textOf("content.email_sequence@1");
  const changed = (place: string, value: unknown) => findProblems(put(data, place, value), limits);
  expect(changed("emails.1.subject", "a".repeat(151))).toEqual({
    "emails.1.subject": "1 character over the limit of 150",
  });
  expect(changed("emails.0.body", " \n ")).toEqual({ "emails.0.body": BLANK });
  expect(changed("emails.0.preview_text", "")).toEqual({});
  for (const day of [61, -1, 1.5, NaN]) {
    expect(changed("emails.2.send_day", day)).toEqual({
      "emails.2.send_day": "A whole number from 0 to 60",
    });
  }
  expect(changed("emails", [])).toEqual({ emails: "At least 3 are needed" });
  const many = Array.from({ length: 7 }, () => (data.emails as unknown[])[0]);
  expect(changed("emails", many)).toEqual({ emails: "6 at most, and there are 7" });
});

it("counts the characters as the server does", () => {
  expect(lengthOf("caf\u00e9 \u{1f6b2}")).toBe(6);
  expect(cutAt("\u{1f6b2}\u{1f6b2}\u{1f6b2}", 2)).toEqual(["\u{1f6b2}\u{1f6b2}", "\u{1f6b2}"]);
  expect(cutAt("short", 5)).toEqual(["short", ""]);
  expect(cutAt("any", null)).toEqual(["any", ""]);
});

it("counts the room of a text in a request as the server does, in bytes", () => {
  expect(["", "cold", "caf\u00e9", "\u3042", "\u{1f6b2}"].map(bytesOf)).toEqual([0, 4, 5, 3, 4]);
});

it("follows the platform of an ad, however its name is written", () => {
  const { data, limits } = textOf("content.ads@1");
  const room = (platform: string) => {
    const { max, recommended } = roomAt(
      limits,
      put(data, "variants.1.platform", platform),
      "variants.1.headline",
    );
    return [max, recommended];
  };
  expect(room(" google ads")).toEqual([30, null]);
  expect(room("PPC")).toEqual([30, null]);
  // A recommendation does not lift the limit of the field.
  expect(room("Instagram Stories")).toEqual([800, 40]);
  expect(room("Radio")).toEqual([800, null]);
});

it("measures a thread by its longest post", () => {
  const { data, limits } = textOf("content.repurposed@1");
  const thread = (text: string) =>
    findProblems(
      put(data, "pieces.0", { format: "x_thread", content: text }),
      limits,
    )["pieces.0.content"];
  expect(paragraphs("a\n\n\n\n b \n\n")).toEqual(["a", "b"]);
  expect(thread(`${"a".repeat(280)}\n\n${"b".repeat(280)}`)).toBeUndefined();
  expect(thread(`a\n\n${"b".repeat(282)}`)).toBe("2 characters over the limit of 280 in one post");
});

it("reads the server's own list of problems", () => {
  expect(readProblems(["emails.0.subject: Too long: 151", "the whole text: Not this"])).toEqual({
    "emails.0.subject": "Too long: 151",
    "": "Not this",
  });
  expect(readProblems(["No sequence"])).toEqual({ "": "No sequence" });
});
