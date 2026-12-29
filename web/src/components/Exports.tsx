import { type Campaign, api } from "../api/client";
import { type ExportFile, resultsApi } from "../api/results";
import "./Exports.css";

/** Files for one tool each, by the kind of text that they are made from. */
const FILES: { kind: string; file: ExportFile; label: string }[] = [
  { kind: "content.ads@1", file: "ads.csv", label: "Ads (CSV)" },
  { kind: "content.social@1", file: "social-calendar.csv", label: "Social calendar (CSV)" },
  { kind: "content.email_sequence@1", file: "emails.zip", label: "Emails (ZIP)" },
];

export function Exports({ campaign }: { campaign: Campaign }) {
  const files = FILES.filter(({ kind }) => campaign.content.some((item) => item.kind === kind));
  return (
    <section className="exports" aria-labelledby="exports">
      <h2 id="exports">Download</h2>
      <p>
        The brief and every text:{" "}
        <a href={api.exportUrl(campaign.id, "md")} download>
          Markdown
        </a>
        ,{" "}
        <a href={api.exportUrl(campaign.id, "html")} download>
          HTML
        </a>{" "}
        or{" "}
        <a href={api.exportUrl(campaign.id, "json")} download>
          JSON
        </a>
      </p>
      {files.length > 0 && (
        <p>
          For other tools:{" "}
          {files.map(({ file, label }, index) => (
            <span key={file}>
              {index > 0 && ", "}
              <a href={resultsApi.exportUrl(campaign.id, file)} download>
                {label}
              </a>
            </span>
          ))}
        </p>
      )}
      <p className="hint">
        Always the newest versions. Each file says which texts AI wrote, which a person edited and
        which are not approved.
        {files.some(({ file }) => file === "emails.zip") &&
          " The ZIP has every email as HTML and as text."}
        {files.some(({ file }) => file.endsWith(".csv")) &&
          " In a CSV file, a cell that a spreadsheet would run as a formula has a ' in front."}
      </p>
    </section>
  );
}
