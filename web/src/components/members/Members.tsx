import { UserPlus } from "lucide-react";
import { type SubmitEvent, useState } from "react";
import {
  type Member,
  type MemberLink,
  membersApi,
  useChangeMembers,
  useMembers,
} from "../../api/members";
import { type Role, roleName } from "../../lib/may";
import { Dialog } from "../Dialog";
import { Confirm, Field, Loading, Problem, State, Tag } from "../ui";
import { LinkBox } from "./LinkBox";
import { RoleChoice } from "./RoleChoice";
import "./members.css";

const DAY = new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short" });
const day = (iso: string) => DAY.format(new Date(iso));

type Question = { ask: "invite" } | { ask: "change" | "remove"; member: Member };

/** Who works in this workspace. For owners. */
export function Members() {
  const members = useMembers();
  const [question, setQuestion] = useState<Question | null>(null);
  const [link, setLink] = useState<MemberLink | null>(null);
  const [news, setNews] = useState("");
  const close = () => setQuestion(null);
  const ask = (next: Question) => {
    setNews("");
    setQuestion(next);
  };
  const show = (made: MemberLink) => {
    close();
    setLink(made);
  };
  const remove = useChangeMembers((member: Member) => membersApi.remove(member.id));
  return (
    <>
      <p className="hint">
        Everybody here works on the same campaigns, brands and audiences. The history of a campaign
        shows who did what.
      </p>
      {link && <LinkBox key={link.token} link={link} onClose={() => setLink(null)} />}
      <p role="status" className={news ? undefined : "hidden"}>
        {news}
      </p>
      {remove.error && <Problem title="The member was not removed" error={remove.error} />}
      {members.isPending && <Loading what="the members" />}
      {members.error && (
        <Problem
          title="The members could not be loaded"
          error={members.error}
          retry={() => void members.refetch()}
        />
      )}
      {members.data && (
        <table className="members">
          <caption className="hidden">Members of this workspace</caption>
          <thead>
            <tr>
              <th scope="col">Member</th>
              <th scope="col">Role</th>
              <th scope="col">
                <span className="hidden">Change</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {members.data.map((member) => (
              <tr key={member.id}>
                <th scope="row">
                  <strong>{member.name}</strong> {member.you && <Tag>You</Tag>}
                  <span className="sub">{member.email}</span>
                </th>
                <td>
                  {roleName(member.role)}
                  <SignInState member={member} />
                </td>
                <td>
                  <button type="button" onClick={() => ask({ ask: "change", member })}>
                    Change <span className="hidden">{member.name}</span>
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <button type="button" onClick={() => ask({ ask: "invite" })}>
        <UserPlus />
        Invite somebody
      </button>

      {question?.ask === "invite" && <Invite onDone={show} onClose={close} />}
      {question?.ask === "change" && (
        <Change
          member={question.member}
          onRole={(member) => {
            close();
            setNews(`${member.name} has the role ${roleName(member.role)} now.`);
          }}
          onLink={show}
          onRemove={() => ask({ ask: "remove", member: question.member })}
          onClose={close}
        />
      )}
      {question?.ask === "remove" && (
        <Confirm
          title={`Remove ${question.member.name}?`}
          confirm="Remove"
          cancel="Keep"
          onCancel={close}
          onConfirm={() => {
            const { member } = question;
            close();
            remove.mutate(member, {
              onSuccess: () => {
                setNews(`${member.name} is removed.`);
                if (link?.member.id === member.id) setLink(null);
              },
            });
          }}
        >
          {question.member.you
            ? "You are signed out at once and cannot sign in again."
            : `${question.member.name} is signed out at once and cannot sign in again.`}{" "}
          Texts and campaigns stay, and the history keeps the name.
        </Confirm>
      )}
    </>
  );
}

/** Whether the member can sign in. Nothing if so, because that is the usual case. */
function SignInState({ member: { joined, link_expires_at: until } }: { member: Member }) {
  const open = until !== null && new Date(until) > new Date();
  if (joined && !open) return null;
  return (
    <span className="sub">
      {joined ? (
        `Has a link for a new password, until ${day(until ?? "")}`
      ) : open ? (
        <State mark="waiting">Invited, until {day(until)}</State>
      ) : (
        <State mark="warning">The invitation has expired</State>
      )}
    </span>
  );
}

function Invite({ onDone, onClose }: { onDone: (link: MemberLink) => void; onClose: () => void }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("editor");
  const invite = useChangeMembers(membersApi.invite);
  return (
    <Dialog title="Invite somebody" onClose={onClose}>
      <form
        onSubmit={(event: SubmitEvent) => {
          event.preventDefault();
          invite.mutate({ name, email, role }, { onSuccess: onDone });
        }}
      >
        <Field
          label="Name"
          hint="The history shows it beside what this person does."
          autoComplete="off"
          value={name}
          onText={setName}
          required
        />
        <Field
          label="Email"
          hint="To sign in with. Nothing is sent there: you get a link to pass on."
          type="email"
          autoComplete="off"
          value={email}
          onText={setEmail}
          required
        />
        <RoleChoice value={role} onChange={setRole} />
        {invite.error && <Problem title="Nobody was invited" error={invite.error} />}
        <div className="actions">
          <button type="submit" className="primary" disabled={invite.isPending}>
            Make the link
          </button>
          <button type="button" onClick={onClose}>
            Cancel
          </button>
        </div>
      </form>
    </Dialog>
  );
}

function Change({
  member,
  onRole,
  onLink,
  onRemove,
  onClose,
}: {
  member: Member;
  onRole: (member: Member) => void;
  onLink: (link: MemberLink) => void;
  onRemove: () => void;
  onClose: () => void;
}) {
  const [role, setRole] = useState(member.role);
  const change = useChangeMembers((next: Role) => membersApi.setRole(member.id, next));
  const link = useChangeMembers(() => membersApi.newLink(member.id));
  const busy = change.isPending || link.isPending;
  return (
    <Dialog title={member.name} onClose={onClose}>
      <form
        onSubmit={(event: SubmitEvent) => {
          event.preventDefault();
          change.mutate(role, { onSuccess: onRole });
        }}
      >
        <RoleChoice value={role} onChange={setRole} />
        {member.you && role !== member.role && (
          <p className="caution">This is you. After this you cannot manage the members any more.</p>
        )}
        {change.error && <Problem title="The role was not changed" error={change.error} />}
        <button type="submit" className="primary" disabled={busy || role === member.role}>
          Save the role
        </button>
      </form>
      <hr />
      <p>
        {member.joined
          ? "If the password is forgotten, make a new link. The old password works until the link is used."
          : "If the link is lost or has expired, make a new one. The old link then stops working."}
      </p>
      {link.error && <Problem title="There is no new link" error={link.error} />}
      <div className="actions">
        <button
          type="button"
          disabled={busy}
          onClick={() => link.mutate(undefined, { onSuccess: onLink })}
        >
          Make a new link
        </button>
        <button type="button" disabled={busy} onClick={onRemove}>
          Remove...
        </button>
        <button type="button" onClick={onClose}>
          Close
        </button>
      </div>
    </Dialog>
  );
}
