# ADR-069: Navigation, sheets and icons in plain CSS

- **Status:** accepted
- **Date:** 2026-12-30

## Context

The first version of the app was hard to scan. Everything that could be opened was an underlined link,
185 pixels passed before the content began, and a status looked like a button.

## Decision

- The main pages are in a column at the side. On a narrower screen only the icons are left, and on a
  phone the pages are in a menu. The name, the state and the actions of a campaign are in one line above
  its tabs.
- What belongs together is on a sheet with a thin border. Only a menu or a dialog has a shadow, because
  only these are above the page.
- A row of a table opens with a click anywhere on it. It is one real link, so the keyboard and a screen
  reader treat it as before.
- A state has an icon and a word.
- A person can choose light, dark, or what the system says.
- The styles stay plain CSS with one set of variables. Menus and dialogs are those of the browser. The
  one new package is `lucide-react` for the icons.

## Consequences

- Every colour is defined once for light and once for dark. Text has a contrast of at least 4.5:1 and the
  border of a control 3:1. Browser tests check every page with axe
  ([accessibility](../ACCESSIBILITY.md)).
- The preview ([ADR-068](0068-preview-without-a-server.md)) hides what needs a server by the names of its
  parts, so a new part needs a look there.
- The layout was compared with open-source products and design systems. None of their code is in the app.

## Alternatives

- *Tailwind or a component library.* About 12,000 lines of tested components would have been written
  again. The layout was the problem, and a library does not decide it.
- *Tiles with numbers on the first page.* It shows what waits for a person instead.
- *A command palette.* There are five main pages.
