# ADR-067: What people change is counted, and only a person draws a conclusion

- **Status:** accepted
- **Date:** 2026-12-29

## Context

Every generated text, every edit and every approval is stored. Together they say which agent writes texts
that people keep, which words a brand does not want, and whether the critic is worth its model calls.
Nobody could see it.

## Decision

- **Kept words.** Code compares a generated text with the last version that a person approved, word by
  word. The page Runs shows the share for each agent and prompt version. Texts without an approval are
  left out, because nobody has decided.
- **Suggested words.** A word or a phrase of up to four words is suggested as a banned term of the brand
  when people took it out of enough approved texts. A person accepts or rejects it, and either answer is
  final.
- **The critic.** Its verdict is compared with what the person did. A person agrees with a text who
  approves it with at most every tenth word changed.
- **Nothing changes by itself**, and nothing is sent anywhere. The numbers are computed from the versions
  when the page asks.
- **There is a minimum for each statement.** Below it the page shows the counts and no percentage.

| Statement | Minimum | Reason |
| --- | --- | --- |
| Share of kept words | 10 approved texts | One text that is rewritten completely moves the share by about 10 points. With 3 texts it would be 33. |
| The critic and the person often disagree | 10 texts, and more than half | If they really disagree on a quarter of the texts, 6 of 10 happen by chance in 2 of 100 cases. |
| A suggested word | 4 texts in 2 campaigns, and 80% of the texts that had it | If a person takes out any word with a chance of 15%, a word is gone from 4 of 4 texts in 5 of 10,000 cases. |

## Consequences

- The share says how much people change, and not how good a text is. Somebody who approves without
  reading gets 100%.
- Different people, brands and languages are in one number. In a language without spaces, a clause counts
  as one word.
- The newest 200 texts count. Reading them took 0.9 seconds for the numbers and 1.9 for the suggestions
  on a busy laptop.
- A deleted campaign takes its counts with it.

## Alternatives

- *Turning the critic off for one kind of text* when the numbers ask for it. It needs a stored choice, a
  rule for taking results over, and a line in the plan, and it would end the comparison. It is left until
  somebody's numbers ask for it.
