import { type CriticRecord, type Writing, useLearning } from "../../api/learning";
import { count } from "../../lib/text";
import { Loading, Problem } from "../ui";
import "./learning.css";

const NUMBER = new Intl.NumberFormat("en");
const PERCENT = new Intl.NumberFormat("en", { style: "percent" });

/** What people kept of the texts of each agent, and how often the critic saw it like them. */
export function EditReport() {
  const learning = useLearning();
  const report = learning.data;
  return (
    <section className="learning" aria-labelledby="learning">
      <h2 id="learning">How much of the texts you keep</h2>
      {learning.isPending && <Loading what="your edits" />}
      {learning.error && (
        <Problem
          title="Your edits could not be counted"
          error={learning.error}
          retry={() => void learning.refetch()}
        />
      )}
      {report && report.writing.length === 0 && (
        <p>
          Nothing to count yet. When you approve a text of a campaign, it is compared with what the
          agent wrote.
        </p>
      )}
      {report && report.writing.length > 0 && (
        <>
          <p className="hint">
            Each text is compared with the last version that you approved. A value that you replaced
            from the fact sheet counts as kept.
          </p>
          <WritingTable rows={report.writing} needed={report.needed} />
        </>
      )}
      {report && report.critic.length > 0 && (
        <>
          <h3>Do you agree with the critic?</h3>
          <p className="hint">
            The critic checks a text before you see it. You agree with a text if you approve it and
            change at most every tenth word.
          </p>
          <CriticTable rows={report.critic} needed={report.needed} />
        </>
      )}
    </section>
  );
}

function WritingTable({ rows, needed }: { rows: Writing[]; needed: number }) {
  return (
    <table className="kept">
      <caption className="hidden">Words you kept, for each agent and version of its prompt</caption>
      <thead>
        <tr>
          <th scope="col">Agent</th>
          <th scope="col">Words kept</th>
          <th scope="col" className="wide">
            Approved texts
          </th>
          <th scope="col" className="wide">
            Written again
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={`${row.agent_id} ${row.prompt_version}`}>
            <th scope="row">
              {row.agent}
              <span className="sub">Prompt version {row.prompt_version}</span>
              {row.models.map((model) => (
                <span key={model} className="sub">
                  {model}
                </span>
              ))}
            </th>
            <td>
              {row.share === null ? notEnough(row.approved, needed) : PERCENT.format(row.share)}
              <span className="sub">
                {NUMBER.format(row.kept)} of {count(row.words, "word")}
              </span>
              <span className="sub narrow">
                {approved(row)}
                {row.written_again > 0 && `, ${NUMBER.format(row.written_again)} written again`}
              </span>
            </td>
            <td className="wide">
              {NUMBER.format(row.approved)}
              <span className="sub">{NUMBER.format(row.unchanged)} without a change</span>
            </td>
            <td className="wide">{NUMBER.format(row.written_again)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function CriticTable({ rows, needed }: { rows: CriticRecord[]; needed: number }) {
  return (
    <table className="kept">
      <caption className="hidden">Texts that the critic and you judged, by kind</caption>
      <thead>
        <tr>
          <th scope="col">Kind of text</th>
          <th scope="col">Critic and you</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.kind}>
            <th scope="row">{row.title}</th>
            <td>
              <Agreement row={row} needed={needed} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Agreement({ row, needed }: { row: CriticRecord; needed: number }) {
  const agreed = row.texts - row.disagreements;
  return (
    <>
      {row.often === null && notEnough(row.texts, needed)}
      {row.often === false && `You agree on ${agreed} of ${count(row.texts, "text")}`}
      {row.often === true && (
        <strong className="caution">
          You often disagree: on {row.disagreements} of {count(row.texts, "text")}
        </strong>
      )}
      <ul className="sub">
        {row.often === null && <li>{NUMBER.format(agreed)} judged alike</li>}
        {row.passed_changed > 0 && (
          <li>
            {NUMBER.format(row.passed_changed)} passed, and you changed more or had it written again
          </li>
        )}
        {row.failed_kept > 0 && (
          <li>{NUMBER.format(row.failed_kept)} not passed, and you approved it nearly as it was</li>
        )}
      </ul>
    </>
  );
}

const notEnough = (texts: number, needed: number) => `Not enough yet: ${texts} of ${needed} texts`;

const approved = (row: Writing) =>
  `${count(row.approved, "approved text")}, ${NUMBER.format(row.unchanged)} without a change`;
