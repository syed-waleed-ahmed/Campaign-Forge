import { type SubmitEvent, useRef, useState } from "react";
import { Link as PageLink } from "react-router";
import type { Campaign } from "../api/client";
import { type Link, type Links, useLinks, useSetLandingPage } from "../api/results";
import { useMay } from "../lib/may";
import { capital, count } from "../lib/text";
import { Field, Loading, Problem } from "./ui";

/** Addresses that say which text brought a visitor. Code makes them; nothing is counted here. */
export function TaggedLinks({ campaign }: { campaign: Campaign }) {
  const links = useLinks(campaign.id);
  if (links.isPending) return <Loading what="the links" />;
  if (!links.data) {
    return (
      <Problem
        title="The links could not be loaded"
        error={links.error}
        retry={() => void links.refetch()}
      />
    );
  }
  return <LinkList key={links.data.landing_url} campaign={campaign} links={links.data} />;
}

function LinkList({ campaign, links }: { campaign: Campaign; links: Links }) {
  const [url, setUrl] = useState(links.landing_url);
  const set = useSetLandingPage(campaign.id);
  const mayEdit = useMay("edit");
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    set.mutate(url);
  };
  return (
    <>
      {mayEdit ? (
        <form className="line-form" onSubmit={submit} noValidate>
          <Field
            label="Landing page"
            hint="The page of your site that people should reach."
            type="url"
            placeholder="https://"
            value={url}
            onText={setUrl}
            error={set.error?.message}
          />
          <button type="submit" disabled={set.isPending || url.trim() === links.landing_url}>
            {links.landing_url ? "Change" : "Make the links"}
          </button>
        </form>
      ) : (
        !links.landing_url && <p>They need a landing page. An editor can enter it.</p>
      )}
      {links.landing_url &&
        (links.links.length > 0 ? (
          <details open={links.links.length < 6}>
            <summary>{count(links.links.length, "link")} for the newest texts</summary>
            <ul className="links">
              {links.links.map((link) => (
                <TaggedLink key={link.tag} campaign={campaign} link={link} />
              ))}
            </ul>
          </details>
        ) : (
          <p>This campaign has no ads, posts or emails yet.</p>
        ))}
    </>
  );
}

function TaggedLink({ campaign, link }: { campaign: Campaign; link: Link }) {
  const address = useRef<HTMLElement>(null);
  const [said, setSaid] = useState("");
  const name =
    link.kind === "email" ? `Email ${link.number}` : `${capital(link.kind)} ${link.number}, ${link.channel}`;
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link.url);
      setSaid("Copied");
    } catch {
      // Browsers allow it only on https and on this computer.
      if (address.current) getSelection()?.selectAllChildren(address.current);
      setSaid("Selected. Copy it with your keyboard.");
    }
  };
  return (
    <li>
      <PageLink to={`/campaigns/${campaign.id}/content/${link.content_id}`}>{name}</PageLink>{" "}
      <span className="sub">{link.label}</span>
      <div className="address">
        <code ref={address}>{link.url}</code>
        <button type="button" onClick={() => void copy()}>
          Copy <span className="hidden">the link of {name}</span>
        </button>
        <span className="sub" role="status">
          {said}
        </span>
      </div>
    </li>
  );
}
