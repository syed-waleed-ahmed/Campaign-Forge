# Buffer and Brevo

Campaign Forge can hand an approved post to [Buffer](https://buffer.com) and an approved email to [Brevo](https://www.brevo.com). Both arrive as a draft. A post can also be scheduled for its day in the calendar, if you choose that. The app publishes and sends nothing itself.

Neither service is connected until you set its key. You can use one without the other.

**How far this is tested:** the tests use a server of their own that behaves as the documents of Buffer and Brevo said on 2026-12-30. On that day one draft was also made in a real account of each: a post for a channel on X in Buffer, and an email campaign in Brevo. Read back from the services, the post was a draft without a time, and the campaign a draft without recipients and without a time. A post with a time, and a channel on any other network, have not been tried with a real account, so look at your first one of those in Buffer closely. No published post and no sent email has been read back yet: [their numbers](RESULTS.md#what-nobody-has-seen-yet) were tested with the server of the tests only.

## Connect Buffer

1. In Buffer, connect a channel: an account at a network, such as a LinkedIn page.
2. Open https://publish.buffer.com/settings/api, tab **Personal Access**, and choose **New Key**. The app needs four permissions: `account:read`, `posts:read`, `posts:write` and `insights:read`.
3. Put the key into the environment of the server, or into `.env`, and start the server again:

   ```bash
   CF_BUFFER_API_KEY=...
   ```

**A key ends.** Buffer offers 7, 30, 60 or 90 days, or a year, and has 30 days selected. When it has ended, the app says so, and you make a new one.

## Connect Brevo

1. In Brevo, add a sender and confirm its address. Only a confirmed one can be chosen.
2. Open https://app.brevo.com/settings/keys/api and choose **Generate API key**, with the access **Restricted**: **Email campaigns** = All, and **Account** = Read.
3. Set the key and start the server again:

   ```bash
   CF_BREVO_API_KEY=...
   ```

4. The first request can be refused, because Brevo does not know the address of your server yet. Open **Security, Authorized IPs** (https://app.brevo.com/security/authorised_ips): the refused address is listed under **Unauthorized IP addresses**, and one click there allows it. A home connection or a phone can get a new address, and then this comes back.

- **What the key could do.** Brevo has no access that allows a draft and nothing more: "All" also covers sending and deleting campaigns. This app has no request for either. It reads, and it makes a draft with `POST /emailCampaigns`. The tests fail if it ever asks for anything else.
- A key also ends after 90 days without use, whatever its last day is.

## Send something

1. Approve the text: the social calendar, or the email sequence.
2. Choose **Send to Buffer** or **Send to Brevo** at a post or an email, in the calendar of the campaign or in the form of the text.
3. Choose the channel or the sender, and read what will go. Nothing has been sent up to here.

| | Post to Buffer | Email to Brevo |
| --- | --- | --- |
| Goes there | The caption with its hashtags, and the tagged link if the campaign has a landing page | Subject, preview text and body with the call to action and its tagged link, the sender, and a name to find it by |
| Arrives as | A draft, or a post for its day in the calendar at a time you choose, on the clock of the channel | Always a draft |
| You do there | Add the picture, and publish the draft. A scheduled post goes out by itself. | Choose who receives it, check that it has an unsubscribe link, and send it |

A post can only be a draft if

- the campaign has no first day, or the day of the post has passed;
- the network needs a picture or a video: Instagram, Pinterest, TikTok and YouTube. The app makes no pictures, it only describes one;
- the text is longer than X, Instagram or LinkedIn allows;
- the offline demo wrote it.

On a personal Instagram profile and in a Facebook group, Buffer cannot publish by itself. It reminds you to do it by hand.

On a day on which the clocks change in the time zone of the channel, one hour is missing. A time in it becomes as much later as the clock jumps, so 2:30 is 3:30, and the dialog says which time Buffer gets.

Afterwards the post or the email shows where it is, such as "Draft in Buffer". **Settings, All deliveries** lists the last 1,000 posts and emails of each API key or team, and the history of the campaign has a line for each. The app does not notice by itself what you change, publish or delete in Buffer or Brevo later. When a post or an email is out, the page **Results** can ask how it did ([RESULTS.md](RESULTS.md#buffer-and-brevo)).

## When something fails

Buffer and Brevo cannot recognise a repeat. The same request twice makes two posts, so the server repeats one only if certainly nothing was made.

| What happens | What the server does |
| --- | --- |
| No connection was made, or the service says that there were too many requests | It tries again after 15 seconds, 2 minutes, 10 minutes, 1 hour and 5 hours, or later if the service asks for that. What waited for a day has failed. |
| The service refuses the request | It has failed. The entry has the words of the service, with `[address]` in the place of an IP address. |
| The request left, and then no answer came, or an error of the service (HTTP 5xx), or the server stopped | **Unknown.** Nothing is sent again. Look in Buffer or Brevo first, and send it again only if it is not there. |
| The approval was taken back, or the brief or the brand has changed, before the request left | Nothing is sent, and it has failed |
| The link is another one than when you chose to send, because the landing page or the name of the campaign changed | Nothing is sent, and it has failed. Open the post or the email again: the dialog shows it as it is now. |
| Buffer answers that a post that was to be a draft is scheduled or sent | **Unknown**, with those words. Look in Buffer at once. With a real account this has not happened. |

- **Nothing goes twice by accident.** A double click or a second tab gets an answer that says what is there already, and in a team who sent it. To make a second one on purpose, open the post or the email again: the dialog says what is there and asks for a second one.
- The app knows what is there from its list of deliveries, which holds 1,000 for each API key or team. When the list is full, failed tries go first, then entries that a newer one for the same post or email replaced, and only then the oldest of the others. For what has gone, the app does not warn any more, and it cannot ask for its numbers.
- A newer version of a text is a new post. The app does not change or remove the older one in Buffer.
- After you [restore a backup](DEPLOYMENT.md#back-up-and-restore), posts and emails that were waiting in it are "Unknown", because the old server may have sent them.

## Free limits

Read on 2026-12-30. They can change ([FREE_TIER_POLICY.md](FREE_TIER_POLICY.md)).

| Service | Free limits that matter here |
| --- | --- |
| Buffer | 1 key, 3 channels, 10 scheduled posts per channel. Requests: 150 in 15 minutes, 600 in 24 hours, and in 30 days 1,000 for each channel, at most 3,000 |
| Brevo | 100 requests per hour for campaigns and senders |

The app asks for the channels and the senders when you open the dialog, and keeps the answer for two minutes. The page Results uses the same limits when it asks for numbers ([how many requests it makes](FREE_TIER_POLICY.md#requests-for-results)).

## Several people on one server

A key belongs to the server. Everyone with an API key of this server can make drafts and scheduled posts in the same accounts, so set the keys only if all of them may. The page Results asks only for the posts and emails of the campaign that is open, so nobody gets the numbers of somebody else there. If more than one API key or team uses the server, an IP address in the words of a service is left out, because it can be the one of the server. A team and the key of the same campaigns count as one. What the list of deliveries and the history keep of these words has `[address]` in the place of every IP address, also for somebody who has the server alone: the server can be shared by the time somebody reads them.

In a [team](DEPLOYMENT.md#a-team), an approver or an owner can send. Everybody else sees where a post or an email is. The page **Deliveries**, the history and the dialog say who sent it, and so does the answer to a colleague who sends the same one again; Buffer and Brevo do not get the name.

The keys are handled like every other key: from the environment only, never in a log, an answer or an export. Why it was built like this: [ADR-070](DECISIONS.md).
