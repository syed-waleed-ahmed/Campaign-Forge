import { expect, it } from "vitest";
import { type Email, findProblems, readProblems } from "./emails";

const EMAIL: Email = {
  send_day: 0,
  purpose: "Introduce",
  subject: "Hello",
  preview_text: "",
  body: "Text",
  call_to_action: "Read more",
};
const LIMITS = {
  subject: { max: 10, recommended: 6 },
  preview_text: { max: 5, recommended: null },
};
const problems = (...changes: Partial<Email>[]) =>
  findProblems({ emails: changes.map((change) => ({ ...EMAIL, ...change })) }, LIMITS);

it("accepts what the server accepts", () => {
  expect(problems({}, { subject: "1234567890", send_day: 60 })).toEqual({});
});

it("finds the field that the server would refuse", () => {
  expect(problems({}, { subject: "12345678901", preview_text: "123456" })).toEqual({
    "emails.1.subject": "1 character over the limit of 10",
    "emails.1.preview_text": "1 character over the limit of 5",
  });
  expect(Object.keys(problems({ body: "  ", send_day: 61 }, { send_day: NaN }))).toEqual([
    "emails.0.send_day",
    "emails.0.body",
    "emails.1.send_day",
  ]);
});

it("reads the server's own list of problems", () => {
  expect(readProblems(["emails.0.subject: Too long: 151", "Not a sequence"])).toEqual({
    "emails.0.subject": "Too long: 151",
    "": "Not a sequence",
  });
});
