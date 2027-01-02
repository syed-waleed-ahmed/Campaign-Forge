# Results of a campaign

The page **Results** of a campaign shows what the campaign did: by channel, by day and by text. Its numbers come from
the sources below. Campaign Forge estimates none of them.

Contents:

- [Where the numbers come from](#where-the-numbers-come-from)
- [Links that name a text](#links-that-name-a-text)
- [Import a file](#import-a-file)
- [Google Analytics](#google-analytics)
- [Buffer and Brevo](#buffer-and-brevo)
- [Two sources for one channel](#two-sources-for-one-channel)
- [Visits and clicks side by side](#visits-and-clicks-side-by-side)

## Where the numbers come from

| Source | What it knows | Setup |
| --- | --- | --- |
| A CSV file, such as the report of an ad tool | Impressions, clicks, conversions, spend and revenue, as the channel counted them | None |
| [Google Analytics](#google-analytics) | Visits of your website through the links of your texts, and the key events in them | Once for the server |
| [Buffer](#buffer-and-brevo) | Impressions and clicks of the posts that the campaign sent there | [Its key](CONNECTORS.md#connect-buffer) |
| [Brevo](#buffer-and-brevo) | Clicks in the emails that the campaign sent there | [Its key](CONNECTORS.md#connect-brevo) |

All of them work the same way: you see what was understood and what is left out, and then you save it. Nothing is
fetched on its own. In a [team](DEPLOYMENT.md#a-team), everybody who may edit can get and save results.

## Links that name a text

Under **Links for your texts** at the bottom of the page, enter your landing page. Every ad, post and email then gets
a link of its own, with tags that web analytics reads:

| Tag | Content | Example |
| --- | --- | --- |
| `utm_source` and `utm_medium` | The channel and its kind: `paid`, `social` or `email` | `linkedin`, `social` |
| `utm_campaign` | The name of the campaign, in small letters with hyphens | `summer-launch` |
| `utm_content` | The text and its version | `ads-2-v3`, the second ad in version 3 |

Publish these links. Without them nobody can tell which text brought a visit.

## Import a file

Save a report as CSV with one row for each day and channel. It needs a column for the day, one for the channel, and
at least one of impressions, clicks, conversions, spend and revenue. A column `utm_content` is optional and says which
text a row belongs to. If two files have the same day and channel, the newer one counts. A file can have 20,000 rows.
[API.md](API.md) has the accepted column names and formats.

## Google Analytics

Campaign Forge asks the Google Analytics Data API for the visits of your tagged links
([ADR-074](decisions/0074-results-from-google-analytics.md)). It can only read. This part is tested against a
stand-in for Google that answers as the documentation describes, and **not yet with a real property**.

### Set it up

You need a Google Analytics 4 property, the role Administrator on it, and a Google account that can make a project in
Google Cloud.

1. **Install the extra** that signs in to Google: `pip install -e ".[google]"`. The Docker image has it.
2. **Make a project** in the [Google Cloud console](https://console.cloud.google.com/), or take one that you have. In
   its API library, look for **Google Analytics Data API** and enable it.
3. **Make a service account** in the project, under **IAM & Admin > Service Accounts**. It needs no role in the
   project. Copy its email address, which ends with `.iam.gserviceaccount.com`.
4. **Make a key** for it: open the account, then **Keys > Add key > Create new key > JSON > Create**. The browser
   downloads the file once. Put it where only the user of the server can read it, and not into the folder of Campaign
   Forge. If the console refuses, [your organization forbids such keys](#if-it-does-not-work).
5. **Let it read the property.** In Google Analytics, open **Admin > Property > Property access management**, add the
   email address of the service account, and give it the role **Viewer**.
6. **Find the number of the property** under **Admin > Property > Property settings**. It has digits only. An id that
   begins with `G-` belongs to a data stream and does not work here.
7. **Tell the server**, in `.env` or in its environment, and start it again:

   ```bash
   CF_GA4_PROPERTY_ID=123456789
   CF_GA4_KEY_FILE=/home/me/keys/analytics-reader.json
   ```

**Settings** then says whether Google Analytics is set up, and what is wrong if it is not. The server asks Google for
the first time when you get results. What counts as a key event is decided in Google Analytics, not here.

### Get results

1. Open **Results** and look for the part **Google Analytics**. The period goes from the first day of the campaign, or
   the day on which you made it, to yesterday.
2. Press **Get results**. You see the visits by channel and by text, what is left out, and what limits the numbers.
3. Press **Save**. Until then nothing has changed.

| Left out | What to do |
| --- | --- |
| The link names a text that is not in this campaign | Somebody changed `utm_content`, or the link is from another campaign with the same name |
| The link names this campaign, but no text | It is a link that you made by hand. Use the links of the page |
| The link names another campaign | If this is an earlier name of the campaign, open **Name in the links** and add it after a comma. You see these names only if you, or you and your team, are the only ones on the server |

- **You can get the same days again.** The newest answer that has a day counts for the whole day, so no visit counts
  twice.
- **A new name for the campaign** changes its new links, but not those that are out. The names that you asked for are
  kept with the import and asked for again. You can type a name as the campaign had it: `Spring Launch` is looked for
  as `spring-launch`.
- **Two campaigns with the same name** each get the visits of both, because Google Analytics cannot tell them apart.
  If the other one is yours, the preview names it. If it can be a campaign of others on the server, the preview says
  only that this is possible. Give each campaign a name of its own before you publish its links.

### What limits the numbers

These sentences stand next to the numbers:

| Sentence | Why |
| --- | --- |
| They were not final yet | Google needs [24 to 48 hours](https://support.google.com/analytics/answer/11198161) to process the data. Get the results again later |
| They are an estimate from a part of the data | The property has so much data that Google read only a [sample](https://support.google.com/analytics/answer/13331292) |
| Small numbers may be held back | Google applies [thresholds](https://support.google.com/analytics/answer/9383630), so that nobody can be recognised |
| Rare links were counted together in one row | A day had too many different links, and Google put the rest into [(other)](https://support.google.com/analytics/answer/13331684) |
| Everything from before a day was cut off | Google keeps the older days of the property only for a limited time |

- **A day without a visit** is a 0 only if nothing can be missing there. Otherwise it has no number.
- **A goal** for visits or key events can be reached by numbers that can still be higher, but not missed by them. If
  they are below the goal, the page says **At least** and **Undecided**.
- **Visits are the sessions** of Google Analytics. Google
  [estimates their number](https://developers.google.com/analytics/blog/2022/hll), so another report can show a
  slightly different one. Visitors whose browser blocks Google Analytics are missing.
- **A day** begins where the time zone of the property says so. The preview names it.

### If it does not work

| Message | What to do |
| --- | --- |
| The Google Analytics Data API is not enabled | Step 2, in the project of the service account. It takes a few minutes until it works |
| The service account may not read this property | Step 5, and the number of step 6 |
| Google does not accept the key | It was deleted or the account is disabled: make a new one, step 4 |
| The clock of the server is wrong | A sign-in is valid for a short time only: set the clock |
| The free quota is used up | [It comes back](FREE_TIER_POLICY.md#google-analytics) within the hour or the day |
| Google Analytics got 30 requests from you or your team within an hour, or 100 from this server | Wait as long as the message says. All who use the server share the quota of the property |
| Google Analytics answered with something that cannot be read | Get the results again. On a busy website, visits can come in while a long answer is read, and its parts then do not fit together |

If the console does not let you make a key, the rule `iam.disableServiceAccountKeyCreation` is on. It is the default
in organizations that were made [since 3 May 2024](https://docs.cloud.google.com/iam/docs/keys-create-delete). Whoever
runs the organization can turn it off for this project. A project without an organization does not have it.

### What Google gets, and who can read what

- **Google gets** the period, the names in `utm_campaign` and the form of the tags. It gets no text, no brief and no
  other number.
- **The key stays in its file.** The server reads it when it signs in. It is never in the database, in an answer of
  the API, in the log or in a backup.
- **The property belongs to the whole server.** Everyone with an API key, and everyone in a team who may edit, can ask
  for the visits of every campaign name in it. Set it up only if all of them may ([security model](SECURITY.md)).
- **To end the access,** remove the service account in **Property access management**. What was saved stays until you
  delete the import.

## Buffer and Brevo

If the campaign [sent posts to Buffer or emails to Brevo](CONNECTORS.md), the page can ask there how they did
([ADR-075](decisions/0075-results-from-buffer-and-brevo.md)). This needs no setup beyond the key. It is tested against
stand-ins that answer as the documents of both describe, and **not yet with a published post or a sent email of a real
account** ([open points](#what-nobody-has-seen-yet)).

1. Open **Results** and look for the part **Buffer** or **Brevo**.
2. Press **Get results**. You see each post or email with its numbers, each one that is left out and why, and what
   saving would change in the rest of the page.
3. Press **Save**. Until then nothing has changed.

The page asks only for what the campaign sent from here, not for a post that you wrote in Buffer. One answer is about
the newest 60 posts or the newest 20 emails, and the preview says how many older ones there are.

### What the numbers are

| | A post in Buffer | An email in Brevo |
| --- | --- | --- |
| Day | On which it went out, in UTC | On which it went out, in UTC |
| Channel | The network it went to | Email |
| Text | The text and the version that were sent from here, also if somebody changed the words there | The same |
| Impressions | `impressions`: "How many times your post was shown on screen" | None |
| Clicks | `clicks`: "How many times people clicked on your post" | `clickers`: "Number of total clicks for the campaign" |

- **They are totals** since the post or the email went out, and stand on that day, although many came later.
- **Get them again later.** The newest total of a text in a channel takes the place of the older one, so no number
  counts twice. Buffer asks the networks once a day. It stops after 30 days (X after 20, YouTube after 90).
- **A 0 in Buffer** can also mean that the network did not report the number. So 0 impressions is never taken as a
  number. 0 clicks is taken only if another post of the same account has clicks in the same answer. Every other 0 is
  an empty cell.
- **An email has no impressions.** Brevo says how many emails were delivered and opened. Neither is how often one was
  seen, because programs open emails too.
- **Not taken,** because the page has no number with the same meaning: views, reach, reactions, comments and shares in
  Buffer; deliveries, openings, readers who clicked, unsubscriptions, bounces and complaints in Brevo.
- **Conversions, spend and revenue** are in neither service. A total of the campaign needs the number of every row, so
  these totals are empty once such rows are there. The preview says which ones.
- **The same text twice in one channel** has a row for each post, and they are added. Two accounts at one network are
  one channel.

### What is left out

| Reason | What it means |
| --- | --- |
| It is a draft, or it is planned, waits for an approval, was stopped or could not be published | It has no number before it is out |
| Buffer reminded somebody to publish it | Buffer does not know what became of the post, unless somebody marks it as published there |
| It is out, but not counted yet | Get the results again the next day |
| No impressions or clicks above 0 | The network does not report them to Buffer, or there were none. The network itself may show more |
| The service does not say when it went out | By its documents, Brevo gives the date only for an email with the state "sent" |
| It is not in Buffer or Brevo any more | Somebody deleted it there. At the network, a post can still be there |
| Its account is not in Buffer any more | Somebody removed the channel |
| Buffer does not show it to the key | The key needs the [four permissions](CONNECTORS.md#connect-buffer) |
| It may be there, but no answer said so when it was sent | Its number at the service is not known here. Look there |

None of them becomes a 0. If one had a number before, that number stays, and the preview says so.

### If the services give no answer

| Message | What to do |
| --- | --- |
| Buffer does not have some of these posts any more, and there can be more | Ask again. The server remembers for a day which posts are gone and leaves them out |
| Buffer does not show some of these posts to this key | Make a key with the four permissions |
| Too many requests from you, your team or the server | Wait as long as the message says. All who use the server share the [limits of the account](FREE_TIER_POLICY.md#requests-for-results) |
| Anything else | The message has the words of the service. Nothing is saved: an answer is taken whole or not at all |

### What nobody has seen yet

These points need a published post or a sent email. The documents of both services, read on 2026-12-30, do not settle
them. **UNVERIFIED:**

- which networks report both impressions and clicks to Buffer. A draft for X had both in its list.
- what Buffer answers for a post whose channel was removed. The program finds out with a look at the channels.
- whether a free account of Buffer still gets the numbers of a post after 31 days. The documents say no for sums over a
  period, and nothing for single posts.
- whether the clicks of Brevo contain those of programs that check a link before a person reads the email.

## Two sources for one channel

A file and a service never replace each other. A file can have the same posts as Buffer, or others such as the ads of
the channel, and only you know which. So both count, and where both have impressions or clicks for a channel or a text,
the page says that **some numbers may count twice**. If they are about the same posts, delete one of the two imports.

One case stays hidden: the file calls the channel something else, such as "Company page", and names no text. So the
preview of a service also lists the channels of your files.

## Visits and clicks side by side

A click is what the channel counted. A visit is what your website counted. They differ: a click can end before the page
has loaded, and a second click soon after the first is the same visit. The page therefore shows both in columns of
their own, and never adds them up. The same holds for conversions and key events.

**Key events per visit** is not a rate, because one visit can have several. If you compare two texts by it, the test
assumes that hardly any visit has more than one, and the page says so. If a text has more key events than visits, the
two are not compared.
