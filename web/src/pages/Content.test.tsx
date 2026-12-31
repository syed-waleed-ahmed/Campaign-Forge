import { screen, waitFor, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { Content, Note } from "../api/client";
import {
  CAMPAIGN,
  CHECK,
  EMAILS,
  SAVE,
  SESSION,
  VERSION,
  acceptEdit,
  campaignWith,
  contentOf,
  loadOf,
  openText,
  refusal,
  serve,
} from "../test-content";

async function openEditor(content: Content = contentOf(EMAILS)) {
  const server = serve(content);
  const user = await openText();
  const subject = screen.getAllByLabelText<HTMLTextAreaElement>("Subject line")[0];
  if (!subject) throw new Error("There is no email.");
  const old = subject.value;
  await user.clear(subject);
  await user.type(subject, "Changed");
  return { server, user, subject, old };
}

it("shows a refusal of the server at its field and keeps the text", async () => {
  const { server, user, subject } = await openEditor();
  server.answers[SAVE] = [
    422,
    refusal("invalid_edit", "The text does not fit its contract.", [
      "emails.0.subject: Not this word",
    ]),
  ];
  await user.click(screen.getByRole("button", { name: "Save as version 2" }));
  await screen.findByText("Not this word");
  expect(subject.value).toBe("Changed");
  expect(subject.getAttribute("aria-invalid")).toBe("true");
  expect(document.activeElement).toBe(subject);
  // The message is about the text as it was.
  await user.type(subject, "!");
  expect(screen.queryByText("Not this word")).toBeNull();
});

it("lists what to check with its field and its words, and leads to the field", async () => {
  const content = contentOf(EMAILS);
  const body = (content.data.emails as { body: string }[])[1]?.body ?? "";
  const quote = body.slice(0, 4);
  const path = "emails.1.body";
  const note: Note = { source: "claim", path, quote, message: "Why", can_accept: false };
  const { user } = await openEditor({ ...content, notes: [note] });
  const notes = screen.getByRole("region", { name: "To check (1)" });
  expect(within(notes).getByText(quote)).toBeTruthy();
  await user.click(within(notes).getByRole("button", { name: "Email 2, body" }));
  const field = document.activeElement as HTMLTextAreaElement;
  expect(field.value).toBe(body);
  // The reason is at the field, and part of what a screen reader says about it.
  const described = (field.getAttribute("aria-describedby") ?? "").split(" ");
  expect(described.map((id) => document.getElementById(id)?.textContent)).toEqual([`${quote} Why`]);
});

it("opens at the field that the address names, once", async () => {
  const server = serve(contentOf(EMAILS));
  acceptEdit(server, contentOf(EMAILS));
  const user = await openText(undefined, "#emails.2.subject");
  const subject = screen.getAllByLabelText("Subject line")[2];
  await waitFor(() => expect(document.activeElement).toBe(subject));
  const body = screen.getAllByLabelText("Body")[0] as HTMLTextAreaElement;
  await user.type(body, "!");
  await user.keyboard("{Control>}s{/Control}");
  await screen.findByRole("link", { name: "Version 2" });
  expect(document.activeElement).toBe(body);
});

it("keeps the text when the session has ended", async () => {
  const { server, user, subject } = await openEditor();
  server.answers["GET /session"] = server.answers[SAVE] = [401, refusal("unauthorized", "Sign in.")];
  await user.click(screen.getByRole("button", { name: "Save as version 2" }));
  await screen.findByText("Your session has ended");
  expect(subject.value).toBe("Changed");

  server.answers["GET /session"] = [200, SESSION];
  acceptEdit(server, contentOf(EMAILS));
  await user.click(screen.getByRole("button", { name: "I have signed in" }));
  await user.click(screen.getByRole("button", { name: "Save as version 2" }));
  await screen.findByRole("link", { name: "Version 2" });
  expect(screen.queryByText("Your session has ended")).toBeNull();
  expect(screen.queryByRole("region", { name: "Unsaved changes" })).toBeNull();
});

it("has nothing to save when a change is undone", async () => {
  const { user, subject, old } = await openEditor();
  expect(screen.getByRole("region", { name: "Unsaved changes" })).toBeTruthy();
  await user.clear(subject);
  await user.type(subject, old);
  expect(screen.queryByRole("region", { name: "Unsaved changes" })).toBeNull();
});

it("shows a text without a form to read", async () => {
  const content = { ...contentOf(EMAILS), kind: "plugin.note@1", html: "<p>A note</p>" };
  serve(content);
  await openText(() => screen.findByRole("article"));
  expect(screen.getByRole("article").textContent).toBe("A note");
  expect(screen.queryByRole("textbox")).toBeNull();
});

it("says what was not checked, and where the key messages stand", async () => {
  const message = "There are no word rules for German.";
  const { server, user, subject } = await openEditor(
    contentOf(EMAILS, {
      language: "de",
      word_rules: { language: "de", name: "German", state: "none", message },
      key_messages: [
        { text: "Free returns", places: ["emails.0.body", "emails.1.body"] },
        { text: "Made in Turin", places: [] },
      ],
    }),
  );
  const unchecked = screen.getByRole("region", { name: "Claims not checked" });
  expect(within(unchecked).getByText(message)).toBeTruthy();
  const messages = within(screen.getByRole("region", { name: "Key messages" }));
  expect(messages.getByText("Word for word in: Email 1, body and Email 2, body.")).toBeTruthy();
  expect(messages.getByText(/^Not found word for word\./)).toBeTruthy();

  // While someone types, the places are those of the last check.
  const key_messages = [{ text: "Made in Turin", places: ["emails.0.subject"] }];
  server.answers[CHECK] = [200, { notes: [], problems: [], key_messages }];
  await user.type(subject, " in Turin");
  expect(await messages.findByText("Word for word in: Email 1, subject line.")).toBeTruthy();
  expect(messages.queryByText(/^Not found/)).toBeNull();
});

it("names the language of what people read, and not of what is for the team", async () => {
  await openEditor(contentOf(EMAILS, { language: "it" }));
  const langOf = (label: string | RegExp) => screen.getAllByLabelText(label)[0]?.lang;
  expect(langOf("Body")).toBe("it");
  expect(langOf(/^Purpose/)).toBe("");
  expect(langOf("Name of the sequence")).toBe("");
  expect(screen.getAllByText("Opened")[0]?.lang).toBe("en");
  expect(screen.getAllByText("Opened")[0]?.parentElement?.lang).toBe("it");
});

it("keeps the focus near when a version is restored at once", async () => {
  const content = contentOf(EMAILS);
  const server = serve(content);
  const version = (number: number): Content => ({
    ...content,
    newest_version: Math.max(number, 2),
    version: { ...VERSION, number, origin: number === 1 ? "generated" : "restored" },
  });
  server.answers[CAMPAIGN] = [200, campaignWith(content, 2)];
  server.answers[loadOf(1)] = [200, version(1)];
  server.answers["POST /campaigns/cmp-1/content/itm-1/versions/1/restore"] = [201, version(3)];
  server.answers[loadOf(3)] = [200, version(3)];
  const user = await openText(
    () => screen.findByRole("button", { name: "Restore this version" }),
    "?version=1",
  );
  // The answer is here before the browser takes the focus from the button that waits for it.
  server.answers[CAMPAIGN] = [200, campaignWith(content, 3)];
  await user.click(screen.getByRole("button", { name: "Restore this version" }));
  await screen.findByText("Version 1 is restored as version 3.");
  await waitFor(() =>
    expect(screen.queryByRole("button", { name: "Restore this version" })).toBeNull(),
  );
  // In an effect, so a moment after the button is gone.
  await waitFor(() =>
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: /^Text/ })),
  );
});
