# Accessibility

Campaign Forge should be usable by everyone who wants to try it. This page says what is in place, what is known not to work well, and how to report a barrier.

## Supported environments

- **Campaign app** (`campaign-forge serve`): current versions of Chrome, Edge, Firefox and Safari, on a desktop or a phone from 360 px wide. The tests run in Chrome only, and by hand in Edge.
- **CLI:** any terminal. Output is plain text and Markdown. `--json` gives machine-readable output for other tools, including screen-reader workflows.
- **HTTP API:** JSON over HTTP. The OpenAPI schema is in [`openapi.json`](openapi.json).

## The campaign app

It aims at WCAG 2.2, level AA. A test opens every page in the light and the dark theme and runs [axe](https://github.com/dequelabs/axe-core) on it. A program finds only a part of the possible barriers. No test with people who use assistive technology was made.

- **Everything works with the keyboard**, with a visible focus. A new page gets the focus, there is a link to skip the navigation, the navigation says which page is open, and Ctrl+S (Cmd+S) saves an edited text.
- **Problems are said where they are**, next to the field and connected to it, and the focus goes to the first one.
- **Lists need no mouse.** Items are added, moved and removed with buttons that name the item. The focus goes along, and a removed item can be put back.
- **The page stays still while you type.** What to check appears below its field, and a screen reader hears of it once.
- **Status is never colour alone.** States have a name and an icon. In a comparison, removed text is struck through and added text is underlined.
- **Nothing is lost by accident.** A brief saves itself. Leaving a changed text asks first, and a change from another window is never overwritten.
- **A text says which language it is in**, when the brief names one, so a screen reader can read it with the right voice.
- **The assistant** is a panel that opens with its button and closes with Escape, which gives the focus back to the button. On a narrow screen it takes the place of the page. Its answers are announced, and what you typed is kept while it is closed.
- **The chart of the results is never the only source.** Its days are in a table below it. A table that is wider than the screen moves inside its own frame, also with the arrow keys.
- **The calendar is a table of weeks, or a list of days.** Both have the same links. A narrow screen starts with the list.
- **Light and dark.** The app looks like the system, or as you choose at the foot of the navigation. In both, text holds at least 4.5:1 against what is behind it, and the borders of controls at least 3:1.
- **A date can be short.** "2 days ago" has the exact time in its title, and a screen reader hears the exact time.
- **Little moves.** Colours change in an eighth of a second. If the system asks for reduced motion, nothing does.
- **Known limitations.** While a run executes, the number of finished steps is announced when it changes. On a tablet the main pages are icons; their names are there for a screen reader and for a mouse that rests on them, but not for a finger. There is no separate high-contrast mode: the light and dark themes are the only two.

## The CLI and the API

- **Text in text form.** Results are Markdown text, and download as Markdown, JSON or HTML. None of the content is an image.
- **Status is never colour alone.** Run and step states are written out ("succeeded", "failed", "waiting for approval"), not only coloured.

## Reporting a barrier

Open an issue (the bug report template works) describing:
- what you tried to do;
- the page or command;
- your browser or terminal, and any assistive technology you use.

Accessibility problems are treated as bugs.
