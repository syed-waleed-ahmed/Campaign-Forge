# Accessibility

Campaign Forge should be usable by everyone who wants to try it. This page says what is in place, what is known not to work well, and how to report a barrier.

## Supported environments

- **Campaign app** (`campaign-forge serve`): current versions of Chrome, Edge, Firefox and Safari, on a desktop or a phone from 360 px wide. The tests run in Chrome only, and by hand in Edge.
- **Streamlit app** (the public demo and `streamlit run app/streamlit_app.py`): current desktop versions of Chrome, Edge, Firefox and Safari. The app is built on [Streamlit](https://streamlit.io/), so keyboard navigation, focus handling and screen-reader support are largely Streamlit's own.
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
- **Known limitations.** While a run executes, the number of finished steps is announced when it changes. On a tablet the main pages are icons; their names are there for a screen reader and for a mouse that rests on them, but not for a finger.

## The Streamlit app, the CLI and the API

- **Charts are never the only source.** Every workflow graph has a table next to it with every step and its agent: in New Run and the Workflow Builder with what is optional, reviewed and needed before it, and in the Run Inspector with its status, tries, review score and timing.
- **Text in text form.** Results are Markdown text, and download as Markdown, JSON or HTML. None of the content is an image.
- **Status is never colour alone.** Run and step states are written out ("succeeded", "failed", "waiting for approval"), not only coloured. In the workflow graph each state also has its own mark: filled when finished, a thick outline while running, a double outline while waiting for approval, a red outline when failed, dashed when skipped. A caption under the graph says what the marks mean.
- **Contrast.** The app has a light and a dark theme and follows the system setting (the app menu at the top right switches it). In both, every text colour the theme sets holds at least 4.5:1 against the surface it sits on, and control borders and the focus colour at least 3:1; the two exceptions Streamlit imposes are listed below. The workflow graph is drawn on its own light sheet in both themes: its text holds at least 4.5:1, and its outlines and arrows at least 3:1.
- **Read-only alternatives.** Everything the Streamlit app does is also available from the CLI, and all of it but the Evaluation Lab from the API.

## Known limitations of the Streamlit app

- **The workflow graphs** are drawn pictures. Each has a short text alternative (the workflow, its steps in order and, for a run, how many finished or were skipped), and the step table next to it carries the detail. On a phone the graph is scaled to the screen width and its labels are small; the full-screen button enlarges it, and the table reads at full size.
- **Data tables** are Streamlit's interactive grid, which can be hard to navigate with a screen reader. The downloads (Markdown, JSON, HTML) contain the same data.
- **The live progress view** refreshes every two seconds while a run executes, which some assistive technology announces repeatedly. The completed run's page does not refresh.
- **Two colours are Streamlit's, not the theme's.** In the dark theme the selected tab's label is 3.9:1 against the page: Streamlit draws it in the primary colour, which also fills the primary buttons under white text, and on this background no colour gives both 4.5:1. In the light theme the numbers in the Provenance viewer are 3.7:1. The unselected tabs, the buttons and the downloads hold 4.5:1.
- **Inline code is small.** Streamlit sets code inside a sentence (a workflow's image prompts, a file name) at 0.75 of the text size, 12 px.
- **There is no separate high-contrast mode.** The light and dark themes are the only two.

## Reporting a barrier

Open an issue (the bug report template works) describing:
- what you tried to do;
- the page or command;
- your browser or terminal, and any assistive technology you use.

Accessibility problems are treated as bugs.
