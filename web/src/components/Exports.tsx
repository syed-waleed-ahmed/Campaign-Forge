import { Download } from "lucide-react";
import { type Campaign, api } from "../api/client";
import { type ExportFile, resultsApi } from "../api/results";
import "./Exports.css";

/** Files for one tool each, by the kind of text that they are made from. */
const FILES: { kind: string; file: ExportFile; label: string }[] = [
  { kind: "content.ads@1", file: "ads.csv", label: "Ads (CSV)" },
  { kind: "content.social@1", file: "social-calendar.csv", label: "Social calendar (CSV)" },
  { kind: "content.email_sequence@1", file: "emails.zip", label: "Emails (ZIP)" },
];

const WHOLE = [
  { format: "md", label: "Markdown" },
  { format: "html", label: "HTML" },
  { format: "json", label: "JSON" },
] as const;

export function Exports({ campaign }: { campaign: Campaign }) {
  const files = FILES.filter(({ kind }) => campaign.content.some((item) => item.kind === kind));
  return (
    <section className="exports panel" aria-labelledby="exports">
      <h2 id="exports">Download</h2>
      <p id="everything" className="sub">
        The brief and every text
      </p>
      <ul className="actions" aria-labelledby="everything">
        {WHOLE.map(({ format, label }) => (
          <li key={format}>
            <a className="button" href={api.exportUrl(campaign.id, format)} download>
              <Download />
              {label}
            </a>
          </li>
        ))}
      </ul>
      {files.length > 0 && (
        <>
          <p id="other-tools" className="sub">
            For other tools
          </p>
          <ul className="actions" aria-labelledby="other-tools">
            {files.map(({ file, label }) => (
              <li key={file}>
                <a className="button" href={resultsApi.exportUrl(campaign.id, file)} download>
                  <Download />
                  {label}
                </a>
              </li>
            ))}
          </ul>
        </>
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
