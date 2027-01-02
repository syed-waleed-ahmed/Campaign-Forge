# Accessibility

This page says what Campaign Forge supports, what is known not to work well, and how to report a barrier.

The campaign app aims at WCAG 2.2, level AA. A test opens every page in the light and the dark theme and
runs [axe](https://github.com/dequelabs/axe-core) on it. Such a tool finds only a part of the possible
barriers, and no test with people who use assistive technology was made.

## Supported environments

| Interface | Support |
| --- | --- |
| Campaign app | Current versions of Chrome, Edge, Firefox and Safari, from 360 px wide. Automated tests run in Chrome only, and Edge is tested by hand |
| Command line | Any terminal. Output is plain text and Markdown, and `--json` gives machine-readable output |
| HTTP API | JSON over HTTP, described in [`openapi.json`](openapi.json) |

## The campaign app

### Keyboard and focus

- Everything works with the keyboard, and the focus is visible.
- A link skips the navigation, and a new page gets the focus.
- Ctrl+S (Cmd+S) saves an edited text.
- Items of a list are added, moved and removed with buttons that name the item. The focus goes along, and
  a removed item can be put back.
- The assistant is a panel that closes with Escape, which gives the focus back to its button. What you
  typed is kept.

### Screen readers

- The navigation says which page is open.
- A problem is written next to its field and connected to it, and the focus goes to the first one.
- Notes that appear while you type are announced once, and the page does not move.
- Answers of the assistant, and the number of finished steps of a run, are announced when they change.
- A text says which language it is in when the brief names one, so that it is read with the right voice.
- A short date such as "2 days ago" also has the exact time.
- The chart of the results has a table with the same days below it.
- The calendar is a table of weeks or a list of days, with the same links.

### Colour, size and motion

- Text has a contrast of at least 4.5:1 in both themes, and the border of a control at least 3:1.
- Status is never colour alone. States have a name and an icon. In a comparison, removed text is struck
  through and added text is underlined.
- The app follows the light or dark theme of the system, or the one you choose at the foot of the
  navigation.
- A table that is wider than the screen moves inside its own frame, also with the arrow keys.
- Colours change in an eighth of a second. With reduced motion set in the system, nothing moves.

### No lost work

- A brief saves itself. Leaving a changed text asks first.
- A change from another window is never overwritten.

## Known limitations

- On a tablet, the main pages are icons. Their names are there for a screen reader and for a mouse that
  rests on them, but not for a finger.
- There is no high-contrast theme besides light and dark.
- Firefox and Safari are not part of the automated tests.

## The command line and the HTTP API

- Results are Markdown text, and campaigns download as Markdown, JSON or HTML. No content is an image.
- The state of a run or a step is written out, for example "succeeded", "failed" or "waiting for
  approval", and not only coloured.

## Report a barrier

Open an issue with the
[bug report form](https://github.com/syed-waleed-ahmed/Campaign-Forge/issues/new/choose) and describe

- what you tried to do;
- the page or the command;
- your browser or terminal, and the assistive technology you use.

Accessibility problems are treated as bugs.
