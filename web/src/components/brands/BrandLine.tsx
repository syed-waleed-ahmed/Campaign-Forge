import { Link } from "react-router";
import { useBrandCheck } from "../../api/brands";
import type { Campaign } from "../../api/client";
import { brokenRules } from "../../lib/brand";
import { count } from "../../lib/text";
import { State } from "../ui";

/** Whether the texts of a campaign keep the rules of its brand, in one line. */
export function BrandLine({ campaign, brand }: { campaign: Campaign; brand: string }) {
  const check = useBrandCheck(campaign);
  if (!check.data) return null; // the page of the check says what is wrong
  const broken = brokenRules(check.data);
  return (
    <p className="panel">
      <State mark={broken > 0 ? "warning" : "done"}>
        {broken > 0
          ? `${count(broken, "rule")} of ${brand} ${broken === 1 ? "is" : "are"} not kept.`
          : `No rule of ${brand} is known to be broken.`}
      </State>{" "}
      <Link to={`/campaigns/${campaign.id}/content/brand-check`}>Brand check</Link>
    </p>
  );
}
