# Results of a campaign

The page **Results** of a campaign shows what the campaign did: by channel, by day, and by text. Its numbers come from two places, and nothing on the page is an estimate of Campaign Forge.

| Where from | What it knows | Set it up |
| --- | --- | --- |
| A CSV file, such as the report of an ad tool | Impressions, clicks, conversions, spend and revenue, as the channel counted them | Not needed |
| [Google Analytics](#google-analytics) | Visits of your website that came through the links of your texts, and the key events in them | Once for the server |

Both work the same way: you see what was understood and what is left out, and only then you save it. Nothing is fetched on its own.

- [Links that name a text](#links-that-name-a-text)
- [Import a file](#import-a-file)
- [Google Analytics](#google-analytics)
- [Visits and clicks side by side](#visits-and-clicks-side-by-side)

## Links that name a text

At the bottom of the page, enter your landing page. Every ad, post and email then gets a link of its own, with tags that web analytics reads:

- `utm_campaign` is the name of the campaign, in small letters with hyphens: `summer-launch`.
- `utm_content` is the text and its version: `ads-2-v3` is the second ad in version 3.

Publish these links. Without them nobody can tell which text brought a visit.

## Import a file

Save a report as CSV with one row for each day and channel. It needs a column for the day, one for the channel, and at least one of impressions, clicks, conversions, spend and revenue. A column `utm_content` is optional: it says which text a row belongs to. If two imports have the same day and channel, the newer one counts. [API.md](API.md#results) has the details.

## Google Analytics

Campaign Forge asks the Google Analytics Data API for the visits of your tagged links. It can only read. This part was tested against a stand-in for Google that answers as the documentation describes, and **not yet with a real property**.

### Set it up

You need a Google Analytics 4 property, the role Administrator on it, and a Google account that can make a project in Google Cloud.

1. **Install the extra** that signs in to Google: `pip install -e ".[google]"`. The Docker image has it.
2. **Make a project** in the [Google Cloud console](https://console.cloud.google.com/), or take one that you have. In its API library, look for **Google Analytics Data API** and enable it.
3. **Make a service account** in the project, under **IAM & Admin > Service Accounts**. It needs no role in the project. Copy its email address, which ends with `.iam.gserviceaccount.com`.
4. **Make a key** for it: open the account, then **Keys > Add key > Create new key > JSON > Create**. The browser downloads the file once. Put it where only the user of the server can read it, and not into the folder of Campaign Forge. If the console refuses, your organization forbids such keys ([below](#if-it-does-not-work)).
5. **Let it read the property.** In Google Analytics, open **Admin > Property > Property access management**, add the email address of the service account, and give it the role **Viewer**.
6. **Find the number of the property** under **Admin > Property > Property settings**. It has digits only. An id that begins with `G-` belongs to a data stream and does not work here.
7. **Tell the server**, in `.env` or in its environment, and start it again:

   ```bash
   CF_GA4_PROPERTY_ID=123456789
   CF_GA4_KEY_FILE=/home/me/keys/analytics-reader.json
   ```

**Settings** then says whether Google Analytics is set up, and what is wrong if it is not. Google is asked for the first time when you get results.

What is a key event is decided in Google Analytics, not here.

### Get results

1. Open **Results** and look for the part **Google Analytics**. The period goes from the first day of the campaign to yesterday. If the campaign has no first day, it goes from the day on which you made it.
2. Press **Get results**. You see the visits by channel and by text, what is left out, and what limits the numbers.
3. Press **Save**. Until then nothing has changed.

| Left out | What to do |
| --- | --- |
| The link names a text that is not in this campaign | Somebody changed `utm_content`, or the link is from another campaign with the same name |
| The link names this campaign, but no text | It is a link that you made by hand. Use the links of the page. |
| The link names another campaign | If this is an earlier name of the campaign, open **Name in the links** and add it after a comma. Only the user of this computer sees these names, and a team on the same campaigns if nobody else can use the server. |

- **You can get the same days again.** The newest answer that has a day counts for the whole day, and the rows of earlier ones are replaced. No visit counts twice.
- **A new name for the campaign** changes its new links, but not those that are out. The names that you asked for are kept with the import and asked for again the next time. You can type a name as the campaign had it: `Spring Launch` is looked for as `spring-launch`.
- **Two campaigns with the same name** cannot be told apart in Google Analytics, so each gets the visits of both. If the other one is yours, the preview names it, also if it has another name by now. If others than you and your team can use the server, it can be a campaign of theirs. The preview then says only that this is possible. Give each campaign a name of its own before you publish its links.

### What limits the numbers

These sentences stand next to the numbers, before and after you save them:

| Sentence | Why |
| --- | --- |
| They were not final yet | Google needs [24 to 48 hours](https://support.google.com/analytics/answer/11198161) to process the data. Get the results again later. |
| They are an estimate from a part of the data | The property has so much data that Google read only a [sample](https://support.google.com/analytics/answer/13331292). |
| Small numbers may be held back | Google applies [thresholds](https://support.google.com/analytics/answer/9383630), so that nobody can be recognised. |
| Rare links were counted together in one row | A day had too many different links, and Google put the rest into [(other)](https://support.google.com/analytics/answer/13331684). |
| Everything from before a day was cut off | Google does not give out the older days of the property any more, for example because the time is over for which it keeps them. |

- **A day without a visit** is a 0 only if nothing can be missing there. Otherwise it has no number: a day that Google was still counting, a day that was cut off, and every day if small numbers or rare links can be missing.
- **A goal** for visits or key events can be reached by numbers that can still be higher, but it cannot be missed by them. If they are below the goal, the page says **At least** and **Undecided**.
- Visits are the **sessions** of Google Analytics. Google [estimates their number](https://developers.google.com/analytics/blog/2022/hll), so another report can show a slightly different one.
- Visitors whose browser blocks Google Analytics are missing, as in every report of it.
- A day begins where the time zone of the property says so. The preview names it.

### If it does not work

| Message | What to do |
| --- | --- |
| The Google Analytics Data API is not enabled | Step 2, in the project of the service account. It takes a few minutes until it works. |
| The service account may not read this property | Step 5, and the number of step 6 |
| Google does not accept the key | It was deleted or the account is disabled: make a new one, step 4 |
| The clock of the server is wrong | A sign-in is valid for a short time only: set the clock |
| The free quota is used up | [It comes back](FREE_TIER_POLICY.md#google-analytics) within the hour or the day |
| You or your team have asked 30 times within an hour, or the whole server 100 times | Wait as long as the message says. The limit is there because all who use the server share the quota of the property. |
| Google Analytics answered with something that cannot be read | Get the results again. On a busy website, visits can come in while a long answer is read, and then its parts do not fit together. |

If the console does not let you make a key, the rule `iam.disableServiceAccountKeyCreation` is on. It is on by default in organizations that were made [since 3 May 2024](https://docs.cloud.google.com/iam/docs/keys-create-delete). Whoever runs the organization can turn it off for this project. A project without an organization does not have it.

### What Google gets, and who can read what

- Google gets the period, the names in `utm_campaign` and the form of the tags. It gets no text, no brief and no other number.
- The key stays in its file. The server reads it when it signs in, and it is never in the database, in an answer of the API, in the log or in a backup.
- The property belongs to the whole server. Everyone with an API key, and everyone in a team who may edit, can ask for the visits of every campaign name in it, also of a campaign that is not theirs. So set it up only if all of them may ([SECURITY.md](SECURITY.md)).
- To end the access, remove the service account in **Property access management**. What was saved stays until you delete the import.

## Visits and clicks side by side

A click is what the channel counted. A visit is what your website counted. They are never the same: a click can end before the page has loaded, and a second click soon after the first is the same visit. The page therefore shows both, each in columns of its own, and never adds them up. The same holds for conversions and key events.

**Key events per visit** is not a rate, because one visit can have several. If you compare two texts by it, the test assumes that hardly any visit has more than one, and the page says so. If a text has more key events than visits, they are not compared.
