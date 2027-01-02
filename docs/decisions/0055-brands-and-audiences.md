# ADR-055: Brands and audiences for campaigns

- **Status:** accepted
- **Date:** 2026-12-29

## Context

Brand profiles existed for the engine and the command line, and a campaign could not use one. The brand
check gave one score, so nobody could see which rule was broken. The audience had to be typed again for
each campaign.

## Decision

- **There is one store for brands**, the one of the memory. A save names the content that it started from
  and gets a conflict if that has changed.
- **A campaign names its brand and does not copy it.** A changed term counts everywhere, and the texts
  whose steps read the brand become outdated.
- **A deleted brand is said, not replaced.** The campaign makes no plan until a person chooses another
  brand or none.
- **Two kinds of rules get two kinds of answers.** Code checks banned words, preferred words and required
  sentences at every request, without a cost. Only a model can judge the voice and the "always" and
  "never" rules. It does so rule by rule, in one call that a person starts.
- **The launch check has a rule for the brand**, with the same code.
- **Required sentences come from a person only.** They are looked for word for word.
- **A brand from a website is only a draft.** The program reads one page through the same protected
  fetcher as other sources ([ADR-029](0029-research-tools.md)), and its text goes into one prompt as
  framed data. Only a person who reads the draft can save it.
- **A campaign copies the text of an audience**, because a brief is what the person approves and must not
  change when a list changes elsewhere. The brief says when the audience has changed.
- **Only personas can have a model as their author.** The server finds that out by comparison, and a
  client cannot claim it.

## Consequences

- A page with instructions in it can change the words of a draft and nothing else.
- The offline demo cannot judge a voice. Every such rule is "not judged" there, and there is no score.
- A brand check and a brand draft are runs of their own, with the limits of every run.
- The audience of a brief can have 2,000 characters.
