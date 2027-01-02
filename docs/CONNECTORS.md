# Buffer and Brevo

Campaign Forge can hand an approved post to [Buffer](https://buffer.com) and an approved email to
[Brevo](https://www.brevo.com). Both arrive as a draft. A post can also be scheduled for its day in the calendar, if
you choose that. The app publishes and sends nothing itself ([ADR-070](decisions/0070-buffer-and-brevo-drafts.md)).

Each service is off until you set its key. You can use one without the other.

**How far this is tested.** The tests use a server that behaves as the documents of both services said on 2026-12-30.
On that day, one draft was also made in a real account of each: a post for a channel on X, and an email campaign. Not
tried with a real account are a scheduled post and a channel on any other network, so check your first one of those in
Buffer. The [numbers of published posts and sent emails](RESULTS.md#what-nobody-has-seen-yet) are tested with the
server of the tests only.

## Connect Buffer

1. In Buffer, connect a channel: an account at a network, such as a LinkedIn page.
2. Open https://publish.buffer.com/settings/api, tab **Personal Access**, and choose **New Key**. The app needs four
   permissions: `account:read`, `posts:read`, `posts:write` and `insights:read`.
3. Put the key into the environment of the server, or into `.env`, and start the server again:

   ```bash
   CF_BUFFER_API_KEY=...
   ```

A key ends after 7, 30, 60 or 90 days, or a year. Buffer has 30 days selected. When it has ended, the app says so, and
you make a new one.

## Connect Brevo

1. In Brevo, add a sender and confirm its address. Only a confirmed one can be chosen.
2. Open https://app.brevo.com/settings/keys/api and choose **Generate API key**, with the access **Restricted**:
   **Email campaigns** = All, and **Account** = Read.
3. Set the key and start the server again:

   ```bash
   CF_BREVO_API_KEY=...
   ```

4. Allow the address of your server. Brevo can refuse the first request because it does not know the address. Open
   **Security, Authorized IPs** (https://app.brevo.com/security/authorised_ips): the refused address is listed under
   **Unauthorized IP addresses**, and one click there allows it. A home connection can get a new address, and then this
   comes back.

- **What the key could do.** Brevo has no access that allows a draft and nothing more: "All" also covers sending and
  deleting campaigns. This app has no request for either. It reads, and it makes a draft with `POST /emailCampaigns`.
  The tests fail if it asks for anything else.
- **When it ends.** A key also ends after 90 days without use, whatever its last day is.

## Send something

1. Approve the text: the social calendar, or the email sequence.
2. Choose **Send to Buffer** or **Send to Brevo** at a post or an email, in the calendar of the campaign or in the form
   of the text.
3. Choose the channel or the sender, and read what will go. Nothing has been sent up to here.

| | Post to Buffer | Email to Brevo |
| --- | --- | --- |
| Goes there | The caption with its hashtags, and the tagged link if the campaign has a landing page | Subject, preview text and body with the call to action and its tagged link, the sender, and a name to find it by |
| Arrives as | A draft, or a post for its day in the calendar at a time you choose, on the clock of the channel | Always a draft |
| You do there | Add the picture, and publish the draft. A scheduled post goes out by itself | Choose who receives it, check that it has an unsubscribe link, and send it |

**A post can only be a draft** if:

- the campaign has no first day, or the day of the post has passed;
- the network needs a picture or a video: Instagram, Pinterest, TikTok and YouTube. The app describes a picture but
  makes none;
- the text is longer than X, Instagram or LinkedIn allows;
- the offline demo wrote it.

**Two special cases:**

- On a personal Instagram profile and in a Facebook group, Buffer cannot publish by itself. It reminds you to do it by
  hand.
- On a day on which the clocks change in the time zone of the channel, one hour is missing. A time in it becomes as much
  later as the clock jumps, so 2:30 is 3:30. The dialog says which time Buffer gets.

Afterwards the post or the email shows where it is, such as "Draft in Buffer". The page **Deliveries** lists all of
them (**Settings**, **All deliveries**), and the history of the campaign has a line for each. The app does not notice
what you change, publish or delete in Buffer or Brevo later. When a post or an email is out, the page **Results** can
[ask how it did](RESULTS.md#buffer-and-brevo).

## When something fails

Buffer and Brevo cannot recognise a repeat: the same request twice makes two posts. So the server repeats a request
only if certainly nothing was made.

| What happens | What the server does |
| --- | --- |
| No connection was made, or the service says that there were too many requests | It tries again after 15 seconds, 2 minutes, 10 minutes, 1 hour and 5 hours, or later if the service asks for that. What waited for a day has failed |
| The service refuses the request | It has failed. The entry has the words of the service |
| The request left, and then no answer came, or an error of the service (HTTP 5xx), or the server stopped | **Unknown.** Nothing is sent again. Look in Buffer or Brevo first, and send it again only if it is not there |
| The approval was taken back, or the brief or the brand has changed, before the request left | Nothing is sent, and it has failed |
| The link has changed since you chose to send, because of the landing page or the name of the campaign | Nothing is sent, and it has failed. Open the post or the email again: the dialog shows it as it is |
| Buffer answers that a post that was to be a draft is scheduled or sent | **Unknown**, with those words. Look in Buffer at once |

- **Nothing goes twice by accident.** A double click or a second tab gets an answer that says what is there already. To
  make a second one on purpose, open the post or the email again and confirm it.
- **The app remembers 1,000 deliveries** for each API key or team. When the list is full, failed tries go first, then
  entries that a newer one replaced, and then the oldest. For what has gone from the list, the app gives no warning and
  cannot ask for numbers.
- **A newer version of a text is a new post.** The app does not change or remove the older one in Buffer.
- **After you [restore a backup](DEPLOYMENT.md#back-up-and-restore),** posts and emails that were waiting in it are
  "Unknown", because the old server may have sent them.

## Free limits

Read on 2026-12-30; they can change.

| Service | Free limits that matter here |
| --- | --- |
| Buffer | 1 key, 3 channels, 10 scheduled posts for each channel. Requests: 150 in 15 minutes, 600 in 24 hours, and in 30 days 1,000 for each channel, at most 3,000 |
| Brevo | 100 requests per hour for campaigns and senders |

The app asks for the channels and the senders when you open the dialog, and keeps the answer for two minutes. The page
Results uses the same limits. The sources, and the number of requests it makes, are in the
[free-tier policy](FREE_TIER_POLICY.md#requests-for-results).

## Several people on one server

A key belongs to the server. Everyone with an API key of this server can make drafts and scheduled posts in the same
accounts, so set the keys only if all of them may.

- **In a [team](DEPLOYMENT.md#a-team),** an approver or an owner can send. Everybody else sees where a post or an email
  is. The page **Deliveries**, the history and the dialog say who sent it. Buffer and Brevo do not get the name.
- **Results** are asked only for the posts and emails of the open campaign, so nobody gets the numbers of somebody else.
- **IP addresses** in the words of a service can be the one of the server. They are replaced with `[address]` in the
  list of deliveries and the history, and for everybody if more than one API key or team uses the server.
- **Keys** come from the environment only. They are never in a log, an answer or an export.
