import { useEffect, useRef, useState } from "react";
import type { MemberLink } from "../../api/members";
import { moment } from "../../lib/text";

/** Only a browser on this computer can open such an address. */
const LOCAL = /^(localhost|127\.\d+\.\d+\.\d+|\[::1\])$/;

/** A new link for a member. It is shown only here and only now. */
export function LinkBox({ link, onClose }: { link: MemberLink; onClose: () => void }) {
  const heading = useRef<HTMLHeadingElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const [said, setSaid] = useState("");
  const { name } = link.member;
  const { origin, hostname } = window.location;
  const address = `${origin}/join#token=${link.token}`;
  useEffect(() => heading.current?.focus(), []);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(address);
      setSaid("Copied");
    } catch {
      // Browsers allow it only on https and on this computer.
      field.current?.select();
      setSaid("Selected. Copy it with your keyboard.");
    }
  };
  return (
    <section className="member-link" aria-labelledby="member-link">
      <h3 id="member-link" ref={heading} tabIndex={-1}>
        Give this link to {name}
      </h3>
      <p>
        With it, {name} chooses a password and is signed in. It works once, until{" "}
        {moment(link.expires_at)}. No email is sent, and you cannot see the link again after this.
      </p>
      <div className="address">
        <input
          ref={field}
          type="text"
          readOnly
          aria-label={`Link for ${name}`}
          value={address}
          onFocus={(event) => event.currentTarget.select()}
        />
        <button type="button" className="primary" onClick={() => void copy()}>
          Copy
        </button>
        <button type="button" onClick={onClose}>
          Done
        </button>
      </div>
      <p className="sub" role="status">
        {said}
      </p>
      {LOCAL.test(hostname) && (
        <p className="caution">
          This address opens on this computer only. If {name} works on another one, open Campaign
          Forge at the address that the others use, and make a new link there.
        </p>
      )}
    </section>
  );
}
