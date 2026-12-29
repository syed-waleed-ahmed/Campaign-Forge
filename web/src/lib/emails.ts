import type { Limits } from "../api/client";
import { overLimit } from "../components/ui";

/** The fields of an email that people write. The server sets the others. */
export interface Email {
  send_day: number;
  purpose: string;
  subject: string;
  preview_text: string;
  body: string;
  call_to_action: string;
}

export interface EmailSequence extends Record<string, unknown> {
  emails: Email[];
}

export const LAST_DAY = 60;
const REQUIRED = ["purpose", "subject", "body", "call_to_action"] as const;

/** Problems by the place of their field, such as `emails.0.subject`. */
export type Problems = Record<string, string>;

/**
 * What the server would refuse, found while typing. The server checks everything again and has
 * the last word.
 */
export function findProblems(sequence: EmailSequence, limits: Limits): Problems {
  const problems: Problems = {};
  sequence.emails.forEach((email, index) => {
    const place = (field: string) => `emails.${index}.${field}`;
    if (!Number.isInteger(email.send_day) || email.send_day < 0 || email.send_day > LAST_DAY) {
      problems[place("send_day")] = `A whole number from 0 to ${LAST_DAY}`;
    }
    for (const field of REQUIRED) {
      if (!email[field].trim()) problems[place(field)] = "This cannot be empty";
    }
    for (const [field, limit] of Object.entries(limits)) {
      const value = email[field as keyof Email];
      const problem = typeof value === "string" ? overLimit(value, limit.max) : undefined;
      if (problem) problems[place(field)] = problem;
    }
  });
  return problems;
}

/** The server's list of problems ("emails.0.subject: too long") by place. */
export function readProblems(details: string[]): Problems {
  return Object.fromEntries(
    details.map((detail) => {
      const at = detail.indexOf(": ");
      return at < 0 ? ["", detail] : [detail.slice(0, at), detail.slice(at + 2)];
    }),
  );
}

export function withoutProblem(problems: Problems, place: string): Problems {
  return Object.fromEntries(Object.entries(problems).filter(([other]) => other !== place));
}
