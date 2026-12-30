/** The public preview: the app with a recorded campaign in the place of the server (ADR-068). */
import "../src/styles.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter } from "react-router";
import { answerWith } from "../src/api/client";
import { App, routes } from "../src/app";
import { applyTheme } from "../src/lib/theme";
import { type Sample, createBackend } from "./backend";
import { previewRoutes } from "./pages";
import "./preview.css";
// As text: the type checker would read every word of it otherwise.
import sample from "./sample.json?raw";

const base = import.meta.env.BASE_URL;
answerWith(createBackend(JSON.parse(sample) as Sample, base));

applyTheme();
const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root");
createRoot(root).render(
  <StrictMode>
    <App router={createBrowserRouter(previewRoutes(routes), { basename: base })} />
  </StrictMode>,
);
