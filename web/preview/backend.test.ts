import { expect, test } from "vitest";
import type { Activity } from "../src/api/activity";
import type { Campaign, CampaignList, Comparison, Content, Version } from "../src/api/client";
import { type Data, at, put, textAt } from "../src/lib/places";
import { type Sample, compare, createBackend } from "./backend";
import recording from "./sample.json?raw";

const sample = JSON.parse(recording) as Sample;
const campaign = Object.keys(sample.answers).find((path) => /^\/campaigns\/[^/?]+$/.test(path)) ?? "";

/** The text with this name, and what can be asked about it. */
function open(name: string) {
  const { send } = createBackend(sample, "/sub/");
  const ask = async <T>(method: string, path: string, body?: unknown) => {
    const { status, data } = await send(method, path, { body });
    if (status !== 200) throw new Error((data as { error: { message: string } }).error.message);
    return data as T;
  };
  const item = (sample.answers[campaign] as Campaign).content.find((text) => text.name === name);
  const path = `${campaign}/content/${item?.id}`;
  return {
    ask,
    path,
    newest: item?.version ?? 0,
    version: (number: number) => ask<Content>("GET", `${path}?version=${number}`),
    save: (data: object, note = "") =>
      ask<Content>("POST", `${path}/versions`, { base_version: item?.version, data, note }),
  };
}

test("an edited text is the newest version on every page", async () => {
  const { ask, path, newest, version, save } = open("copy");
  const before = await version(newest);
  expect(before.review).toBe("approved");
  const saved = await save({ ...before.data, tagline: "Cold & <b>hot</b>" }, "Shorter");
  expect(saved.version).toMatchObject({ number: newest + 1, origin: "edited", note: "Shorter" });
  // A new version is not approved, and the old one keeps what it was.
  expect(saved).toMatchObject({ review: "draft", approved_at: null, newest_version: newest + 1 });
  expect(await version(newest)).toMatchObject({ review: "approved", newest_version: newest + 1 });
  expect(saved.html).toContain("<h3>Tagline</h3><p>Cold &amp; &lt;b&gt;hot&lt;/b&gt;</p>");

  const versions = await ask<Version[]>("GET", `${path}/versions`);
  expect(versions.map(({ number }) => number)).toEqual([3, 2, 1]);
  const { content } = await ask<Campaign>("GET", campaign);
  expect(content.find((item) => item.name === "copy")).toMatchObject({
    version: 3,
    origin: "edited",
    review: "draft",
  });
  const { entries } = await ask<{ entries: Activity[] }>("GET", `${campaign}/activity`);
  expect(entries[0]).toMatchObject({ kind: "text_edited", version: 3, note: "Shorter" });
  expect(entries[0]?.id).toBe((entries[1]?.id ?? 0) + 1);
  // The table asks for an order, so its answer is another one.
  for (const list of ["/campaigns?sort=updated", "/campaigns?sort=name"]) {
    const { campaigns } = await ask<CampaignList>("GET", list);
    expect(campaigns[0]?.updated_at, list).toBe(entries[0]?.at);
  }
});

test("nothing is said about key messages in new words", async () => {
  const { ask, path, newest, version, save } = open("copy");
  const { data, key_messages } = await version(newest);
  expect(key_messages.some(({ places }) => places.length > 0)).toBe(true);
  expect((await save({ ...data, body_copy: "Nothing." })).key_messages).toEqual([]);
  const back = await ask<Content>("POST", `${path}/versions/${newest}/restore`, {});
  expect(back.key_messages).toEqual(key_messages);
});

test("each visit starts with the recorded texts", async () => {
  const first = open("copy");
  await first.save((await first.version(1)).data);
  const second = open("copy");
  await expect(second.version(3)).rejects.toThrow("The preview has no recording of this.");
});

test("a recorded note stays while its words are there, and a person can mark them as right", async () => {
  const { ask, path, newest, version, save } = open("ads");
  const { data, notes } = await version(newest);
  const quotes = (content: Content) => content.notes.map(({ quote }) => quote);
  expect(notes.map(({ quote }) => quote)).toEqual(["perfect", "[countries]"]);

  const place = notes[1]?.path ?? "";
  const headline = put(data, "variants.0.headline", "Hot at noon");
  expect(quotes(await save(headline))).toEqual(["perfect", "[countries]"]);
  const marked = await ask<Content>("POST", `${path}/accepted`, { quote: "[countries]" });
  expect(quotes(marked)).toEqual(["perfect"]);
  expect(quotes(await save(headline))).toEqual(["perfect"]);
  const mark = marked.accepted[0]?.id ?? "";
  const again = await ask<Content>("DELETE", `${path}/accepted/${mark}`);
  expect(quotes(again)).toEqual(["perfect", "[countries]"]);
  expect(quotes(await save(put(data, place, "To Italy.")))).toEqual([]);
});

test("an older version comes back as the newest one", async () => {
  const { ask, path, version, newest } = open("plan");
  const first = await version(1);
  const restored = await ask<Content>("POST", `${path}/versions/1/restore`, { base_version: newest });
  expect(restored.version).toMatchObject({ number: newest + 1, origin: "restored", restored_from: 1 });
  expect(restored).toMatchObject({ data: first.data, html: first.html, review: null });
});

test("approval is given and taken back", async () => {
  const { ask, path, newest } = open("ads");
  const approved = await ask<Content>("POST", `${path}/approval`, { version: newest });
  expect(approved.review).toBe("approved");
  expect(approved.approved_at).not.toBeNull();
  const back = await ask<Content>("DELETE", `${path}/approval?version=${newest}`);
  expect(back).toMatchObject({ review: "draft", approved_at: null });
});

test("posts are kept in the order of their day", async () => {
  const { version, newest, save } = open("social");
  const { data } = await version(newest);
  const { data: kept } = await save(put(data, "posts.0.day", 999));
  const days = (kept["posts"] as Data[]).map((post) => Number(post["day"]));
  expect(days).toEqual(days.toSorted((a, b) => a - b));
  expect(textAt(kept, `posts.${days.length - 1}.caption`)).toBe(textAt(data, "posts.0.caption"));
});

test("the comparison finds the same fields as the server", () => {
  const compared = Object.entries(sample.answers).filter(([path]) =>
    /\/content\/[^/]+\/compare\?/.test(path),
  );
  expect(compared.length).toBeGreaterThan(20);
  for (const [path, answer] of compared) {
    const [text = "", query] = path.split("/compare?");
    const asked = new URLSearchParams(query);
    const [old, newer] = ["old", "new"].map(
      (name) => sample.answers[`${text}?version=${asked.get(name)}`] as Content,
    );
    if (!old || !newer) throw new Error(path);
    const paths = ({ changes }: Comparison) =>
      changes.map(({ path, change }) => `${change} ${path}`).toSorted();
    const ours = compare(old, newer);
    expect(paths(ours), path).toEqual(paths(answer as Comparison));
    // Every segment together is the text again.
    for (const { path: place, segments } of ours.changes) {
      const now = segments.filter(({ op }) => op !== "removed").map(({ text }) => text);
      const value = at(newer.data, place) as string | number | undefined;
      expect(now.join("")).toBe(String(value ?? ""));
    }
  }
});

test("what needs a server is refused, and no request is made", async () => {
  const { ask, path } = open("ads");
  await expect(ask("POST", `${path}/check`, { data: {} })).rejects.toThrow("does not check new words");
  for (const [method, address] of [
    ["POST", "/campaigns"],
    ["PATCH", campaign],
    ["POST", `${campaign}/generate`],
    ["DELETE", "/session"],
  ] as const) {
    await expect(ask(method, address)).rejects.toThrow("The preview has no server.");
  }
});

test("a download is a recorded file below the path of the site", () => {
  const { fileUrl } = createBackend(sample, "/sub/");
  expect(fileUrl(`${campaign}/export?format=html`)).toBe("/sub/sample/bottle-launch.html");
});
