# ADR-076: One app: the campaign app

- **Status:** accepted
- **Date:** 2026-12-30

## Context

The project had two apps. The Streamlit app was the first and was the public demo
([ADR-033](0033-streamlit-app.md), [ADR-037](0037-public-live-mode.md)). The campaign app in React came
later ([ADR-044](0044-react-app-for-campaigns.md)) and took over the page for runs, and its preview shows
the app without a server and without a key ([ADR-068](0068-preview-without-a-server.md)). The hosted demo
held the owner's key in an app that anybody could open, and its limits were lost at every restart.
Streamlit also brought large packages, one of them with a security advisory without a fix.

## Decision

- There is one app, the campaign app, and FastAPI serves it. The command line and the API stay.
- The Streamlit app is removed, with its live mode, its extra and its settings.
- The only public demo is the preview. No public instance holds a key.

## Consequences

- This was a breaking change, released as 3.0.0. A setting of the removed app in an environment is
  ignored.
- It supersedes [ADR-006](0006-streamlit-calls-the-core-in-process.md),
  [ADR-018](0018-studios-over-shared-views.md), [ADR-033](0033-streamlit-app.md),
  [ADR-037](0037-public-live-mode.md) and [ADR-038](0038-owner-key-live-runs.md).
- What went with it: running a workflow in the browser without an installation, the graphical workflow
  builder, the page of the Evaluation Lab, and the page for notes of the memory. The command line covers
  the last two, and a custom workflow is a JSON file ([ADR-015](0015-json-workflow-definitions.md)).
- A test fails when anything in the package imports `streamlit`, and the audit of dependencies accepts no
  advisory.

## Alternatives

- *Keeping both apps.* Features for runs existed twice, each with its own pages, tests and documents.
