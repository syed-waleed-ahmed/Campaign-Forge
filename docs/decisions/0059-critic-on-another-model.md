# ADR-059: The critic is another model than the writer, and answers yes/no questions

- **Status:** accepted
- **Date:** 2026-12-29

## Context

A model rates its own text too high. A score from 1 to 5 for "clarity" is a matter of taste: it changes
from one time to the next, and a writer cannot see from it what to change. Live texts also had two faults
that no check named: properties that nobody gave, such as "100% leak-proof", and several emails with the
same body.

## Decision

**The judge**

- The critic tells the router which model wrote the text, and the router takes the next model of the same
  provider that can write an answer of that length. It never changes the provider for this.
- A model that the user chose stays. When a model has to judge its own text, the review says so.

**The score**

- Every kind of text has five or six questions that can be answered with yes or no. The model quotes the
  words that decide the answer.
- Code computes the score: the share of questions answered with yes. A "no" at a question that makes a
  text unusable, such as one about an invented price, caps the score at 0.60, below the threshold of
  0.70. A failed check by code caps it at 0.40.
- A "no" whose quote is not in the text does not count.
- **A review never costs the text.** If the critic gives no usable answer, the text stays without a score
  and is marked as not reviewed.
- A model that reasons before it answers gets extra room for that, and an answer that was cut off is
  asked for once more with half as many tokens on top.

**Invented properties**

- The writers take what the product is and does only from the brief. They do not say that it solves a
  problem of the audience if no given fact shows it.
- Code has a closed list of English words such as "-proof", "certified" and "lightweight". One that
  neither the brief nor the fact sheet backs gets a note and is an open point of the launch check.

**Texts that say the same**

- Two texts say the same if at least 70% of their words are common. Product name, key messages and
  required sentences do not count. The writer is asked once more. If that does not help, the text is kept
  with a note.
- A person is never held to this rule.

## Consequences

- Measured on 2026-12-29 with nine drafts for one product, two rounds each, at Gemini
  ([every verdict](../benchmarks/2026-12-29-critics-gemini-live.json)):

  | | Yes/no questions | Scores from 1 to 5 |
  | --- | --- | --- |
  | Planted defects sent back | 12 of 12 | 6 of 12 |
  | Good drafts sent back | 0 of 6 | 0 of 6 |
  | Tokens for each review | 1,243 | 965 |

  The author of the questions wrote the drafts too. The critic with scores was removed after this.
- At Groq, `openai/gpt-oss-120b` judged four texts as intended, in one round
  ([every verdict](../benchmarks/2026-12-29-critic-groq-live.json)).
- Without the rule for writers, 10 of 12 texts promised to solve a problem that the product does not
  solve, and with it 0 of 12. This is one run with one model and three products
  ([every text](../benchmarks/2026-12-29-writers-gemini-live.json)). For landing pages, product
  descriptions and pictures no effect was shown.
- The sentences against repeats brought equal emails from 6 of 9 to 0 of 9 in the first answers, for one
  brief.
- The limit of 70% was chosen with the texts at hand. Repeated emails and options had 65% to 100% of
  their words in common, and texts written for the preview at most 52%. Two pairs with nearly the same
  point, at 65% to 67%, are missed.
- **Known limits.** The critic misses quiet properties: "fits easily in your backpack" passed in 5 of 5
  reviews. A small model still invents some. The measure for repeats compares words and not meaning, and
  the list of properties is English. A text needs a person who reads it. The
  [benchmarks](../BENCHMARKS.md) have all measurements.
- Mistral and Cloudflare have no default models, so one model does everything there, and every review
  says it.
- The brand check, the safety review and the fact check do not use the rule about the judge, because they
  read texts of several writers.
