# Repeated live campaigns

Written by `evals/repeat_campaigns.py` on 2026-12-30 22:07 UTC. A range is the lowest and the highest value that was seen. The next campaign can be outside of it.

## gemini, full-campaign@1.0.0, from 2026-12-30 21:53 UTC

- Campaigns: 9, of which 9 passed and 0 failed. The plan is 3 briefs x 3 repetitions.
- Missing: none.
- Answered by: gemini-3.1-flash-lite, gemini-3.5-flash-lite.
- Setup: provider gemini; workflow full-campaign@1.0.0; model (small) gemini-3.1-flash-lite; model (standard) gemini-3.5-flash-lite; model (strong) gemini-3.5-flash-lite; commit 4126cba; files 2ca0d71be513; prompts ad_copy 2, art_director 2, audience_research 4, brand_consistency 3, campaign_reporter 2, copywriter 2, critic 3, email_marketing 2, market_research 4, marketing_strategist 2, positioning 2, social_media 2.

| Measured | Campaigns | Median | Range |
| --- | --- | --- | --- |
| Review score of the critic, 0 to 1 | 9 | 1.00 | 0.80 - 1.00 |
| Checks that passed | 9 | 97% | 86% - 100% |
| Warnings | 9 | 1 | 0 - 5 |
| Retries | 9 | 0 | 0 |
| Calls | 9 | 15 | 14 - 17 |
| Requests, with the repeated ones | 9 | 19 | 16 - 21 |
| Tokens | 9 | 19,641 | 17,759 - 28,220 |
| Time in seconds | 9 | 93.4 | 80.9 - 105 |

The time includes every wait for a limit of the provider.

| Brief | Passed | Review score, median and range | Warnings, range |
| --- | --- | --- | --- |
| `baseline-ecommerce` | 3 of 3 | 1.00, 0.80 - 1.00 | 4 - 5 |
| `baseline-b2b-saas` | 3 of 3 | 1.00, 0.82 - 1.00 | 0 - 1 |
| `long-description` | 3 of 3 | 1.00, 0.92 - 1.00 | 0 - 1 |

| Check that did not pass | Decides if a campaign passes | Campaigns |
| --- | --- | --- |
| `copy.risky_claims` | no | 3 of 9 |
| `social.risky_claims` | no | 3 of 9 |
| `ads.grounded` | no | 2 of 9 |
| `ads.risky_claims` | no | 2 of 9 |
| `email.properties_given` | no | 2 of 9 |
| `email.risky_claims` | no | 2 of 9 |
| `copy.properties_given` | no | 1 of 9 |
| `copy.review` | no | 1 of 9 |

| Finished, UTC | Brief | Result | Review | Calls | Tokens | Seconds | Problem |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-30 21:55 | `baseline-ecommerce` 1 | pass | 1.00 | 15 | 19,201 | 105 |  |
| 2026-12-30 21:56 | `baseline-b2b-saas` 1 | pass | 1.00 | 15 | 19,132 | 99 |  |
| 2026-12-30 21:58 | `long-description` 1 | pass | 0.92 | 14 | 22,579 | 81 |  |
| 2026-12-30 21:59 | `baseline-ecommerce` 2 | pass | 1.00 | 15 | 19,641 | 89 |  |
| 2026-12-30 22:01 | `baseline-b2b-saas` 2 | pass | 0.82 | 14 | 17,759 | 104 |  |
| 2026-12-30 22:02 | `long-description` 2 | pass | 1.00 | 14 | 22,113 | 87 |  |
| 2026-12-30 22:04 | `baseline-ecommerce` 3 | pass | 0.80 | 16 | 19,915 | 93 |  |
| 2026-12-30 22:05 | `baseline-b2b-saas` 3 | pass | 1.00 | 15 | 18,475 | 91 |  |
| 2026-12-30 22:07 | `long-description` 3 | pass | 1.00 | 17 | 28,220 | 103 |  |
