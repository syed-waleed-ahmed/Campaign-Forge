import type { ReactNode } from "react";
import type { Preview } from "../../lib/forms";
import { cutAt, lengthOf, paragraphs, roomAt } from "../../lib/limits";
import { join, listAt, textAt } from "../../lib/places";
import { capital } from "../../lib/text";
import { useCase, useForm } from "./form";

/** Fields with a preview beside them, or below them on a small screen. */
export function WithPreview({
  preview,
  place,
  children,
}: {
  preview: Preview | undefined;
  place: string;
  children: ReactNode;
}) {
  const shown = usePreview(preview, place);
  // The fields keep their width while there is nothing to show yet. Only a thread is a choice.
  const beside = shown !== null || (preview !== undefined && preview !== "thread");
  return (
    <div className={beside ? "beside" : undefined}>
      <div className="fields">{children}</div>
      {shown}
    </div>
  );
}

function usePreview(preview: Preview | undefined, place: string): ReactNode {
  const { data } = useForm();
  const found = useCase(place);
  const written = (...names: string[]) => names.some((name) => textAt(data, join(place, name)));
  switch (preview) {
    case "ad":
      return found && written("headline", "primary_text", "description") ? (
        <AdPreview place={place} known={found.names} />
      ) : null;
    case "post":
      return found?.limits["posts[].caption"]?.recommended && written("caption") ? (
        <PostPreview place={place} />
      ) : null;
    case "email":
      return written("subject", "preview_text", "body") ? <EmailPreview place={place} /> : null;
    case "search":
      return <SearchPreview title={data.seo_title === undefined ? "title" : "seo_title"} />;
    case "thread":
      return found?.limits["pieces[].content"]?.per === "paragraph" ? (
        <ThreadPreview place={join(place, "content")} />
      ) : null;
    case undefined:
      return null;
  }
}

/** What people see, on a card of its own. `note` is only for whoever writes it. */
function Figure({
  title,
  from,
  note,
  children,
}: {
  title: string;
  /** Who it comes from. */
  from?: string | undefined;
  note?: ReactNode;
  children: ReactNode;
}) {
  return (
    <figure className="preview">
      <figcaption>{title}</figcaption>
      <div className="card">
        {from && (
          <p className="from">
            <span className="initial" aria-hidden="true">
              {from.charAt(0).toUpperCase()}
            </span>
            {from}
          </p>
        )}
        {children}
      </div>
      {note && <p className="hint">{note}</p>}
    </figure>
  );
}

/** A text as people see it at first: "..." is where it is cut off, and the rest is pale. */
function Cut({ place, or = "" }: { place: string; or?: string }) {
  const { data, limits, lang } = useForm();
  const { max, recommended } = roomAt(limits, data, place);
  const [shown, rest] = cutAt(textAt(data, place).trim() || or, recommended ?? max);
  return (
    <span lang={lang}>
      {shown}
      {rest && (
        <>
          <b>...</b>
          <span className="rest">{rest}</span>
        </>
      )}
    </span>
  );
}

/** The platforms whose ads show only a part of the texts. */
interface ShownOnly {
  fields: string[];
  says: string;
}
const SHOWN_ONLY: Record<string, ShownOnly> = {
  "Google Search": {
    fields: ["headline", "description"],
    says: "An ad in search results shows only the headline and the description.",
  },
  TikTok: {
    fields: ["primary_text", "call_to_action"],
    says: "An ad on TikTok shows only the primary text and the call to action.",
  },
};

function AdPreview({ place, known }: { place: string; known: string[] }) {
  const { data, lang, from } = useForm();
  const written = textAt(data, join(place, "platform")).trim();
  const platform = known.find((name) => name.toLowerCase() === written.toLowerCase()) ?? written;
  const only = SHOWN_ONLY[known[0] ?? ""];
  const shows = (name: string) =>
    textAt(data, join(place, name)).trim() && (!only || only.fields.includes(name));
  return (
    <Figure title={`Preview, ${capital(platform)}`} from={from} note={only?.says}>
      {["primary_text", "headline", "description"].filter(shows).map((name) => (
        <p key={name} className={name === "headline" ? "strong" : undefined}>
          <Cut place={join(place, name)} />
        </p>
      ))}
      {shows("call_to_action") && (
        <p className="pressed" lang={lang}>
          {textAt(data, join(place, "call_to_action"))}
        </p>
      )}
    </Figure>
  );
}

function PostPreview({ place }: { place: string }) {
  const { data, limits, lang, from } = useForm();
  const caption = join(place, "caption");
  const hashtags = listAt(data, join(place, "hashtags"));
  const [, rest] = cutAt(textAt(data, caption), roomAt(limits, data, caption).recommended);
  return (
    <Figure title="Preview" from={from}>
      <p>
        <Cut place={caption} />
      </p>
      {hashtags.length > 0 && (
        <p className={rest && "rest"} lang={lang}>
          {hashtags.join(" ")}
        </p>
      )}
    </Figure>
  );
}

function EmailPreview({ place }: { place: string }) {
  const { data, limits, lang, from } = useForm();
  const text = (name: string) => textAt(data, join(place, name)).trim();
  const room = roomAt(limits, data, join(place, "preview_text"));
  const [start] = cutAt(text("body").replace(/\s+/g, " "), room.recommended);
  return (
    <Figure
      title="In the inbox"
      from={from}
      note={
        !text("preview_text") &&
        start &&
        "Without a preview text, people see the start of the email here."
      }
    >
      <p className="strong">
        <Cut place={join(place, "subject")} />
      </p>
      <p>
        <Cut place={join(place, "preview_text")} or={start} />
      </p>
      <details lang={lang}>
        <summary lang="en">Opened</summary>
        <p className="strong">{text("subject")}</p>
        {paragraphs(text("body")).map((paragraph, index) => (
          <p key={index}>{paragraph}</p>
        ))}
        {text("call_to_action") && <p className="pressed">{text("call_to_action")}</p>}
      </details>
    </Figure>
  );
}

function SearchPreview({ title }: { title: string }) {
  return (
    <Figure title="In search results">
      <p className="strong">
        <Cut place={title} />
      </p>
      <p>
        <Cut place="meta_description" />
      </p>
    </Figure>
  );
}

/** A blank line in the text starts the next post, which is easy to miss in the field. */
function ThreadPreview({ place }: { place: string }) {
  const { data, limits, lang } = useForm();
  const { max } = roomAt(limits, data, place);
  return (
    <Figure title="The posts of the thread" note="A blank line starts the next post.">
      <ol>
        {paragraphs(textAt(data, place)).map((post, index) => (
          <li key={index}>
            <span lang={lang}>{post}</span>{" "}
            <span className={max !== null && lengthOf(post) > max ? "error" : "sub"}>
              {lengthOf(post)} of {max}
            </span>
          </li>
        ))}
      </ol>
    </Figure>
  );
}
