/** The pages of the app as the public preview shows them (ADR-068). */
import type { ReactNode } from "react";
import { Outlet, type RouteObject } from "react-router";
import { Frame, Shell } from "../src/components/Shell";
import { PageTitle } from "../src/components/ui";

const INSTALL = "https://github.com/syed-waleed-ahmed/Campaign-Forge#installation";

interface Page {
  /** What to know about the page here, before the link to the installation. */
  note?: string;
  /** What the link says. */
  install?: string;
  /** Its controls work. Without this the page is for reading: it has no buttons and no input. */
  works?: true;
  /** The page is not here at all. This is its name. */
  leftOut?: string;
}

/** A page that is not in this list is for reading, with the recorded answers, and says so. */
const PAGES: Record<string, Page> = {
  "/": {
    note: "The preview has this one campaign.",
    install: "Install Campaign Forge to start your own.",
  },
  "/campaigns/:id/plan": {
    note: "This is the plan as it was recorded. Nothing is generated here.",
    install: "Install Campaign Forge to generate texts.",
  },
  "/campaigns/:id/launch": {
    note: "This is the check of the recorded texts. It does not see what you change.",
    install: "Install Campaign Forge to check your own.",
  },
  "/campaigns/:id/content": {
    note: "Nothing is generated here. The brand check and the downloads are about the recorded texts, without your changes.",
    install: "Install Campaign Forge to generate texts, or to ask its assistant about them.",
    works: true,
  },
  "/campaigns/:id/content/:itemId": {
    note: "You can edit, compare, restore and approve this text. New words are not checked here.",
    install: "Install Campaign Forge to check them, to ask a model for a change, or to send the text to another program.",
    works: true,
  },
  "/campaigns/:id/content/brand-check": {
    note: "This is the check of the recorded texts. It does not see what you change.",
    install: "Install Campaign Forge to check your own.",
  },
  "/campaigns/:id/results": {
    note: "These numbers are sample data, made up for the preview. No real campaign had them.",
    install: "Install Campaign Forge to import your own.",
  },
  "/campaigns/:id/calendar": { works: true },
  "/campaigns/:id/history": { works: true },
  "/runs": { works: true },
  "/runs/:id": { works: true },
  "/runs/:id/steps/:stepId": { works: true },
  "/audiences/new": {
    leftOut: "New audience",
    note: "The preview has one audience, for reading.",
    install: "Install Campaign Forge to save your own.",
  },
  "/brands/new": {
    leftOut: "New brand",
    note: "The preview has one brand, for reading.",
    install: "Install Campaign Forge to add yours, by hand or from its website.",
  },
  "/deliveries": {
    leftOut: "Deliveries",
    note: "Approved texts go to other programs from here, and the preview has no server to send them.",
    install: "Install Campaign Forge to connect Buffer, Brevo or a webhook.",
  },
  "/webhook": { works: true },
  "/settings": {
    leftOut: "Settings",
    note: "Settings belong to a server, and the preview has none.",
    install: "Install Campaign Forge to see yours.",
  },
  "*": { works: true },
};

/** The routes of the app without the sign-in, each page with what the preview says about it. */
export function previewRoutes(routes: RouteObject[], above = ""): RouteObject[] {
  return routes
    .filter((route) => route.path !== "/login" && route.path !== "/join")
    .map((route) => {
      const path = route.path?.startsWith("/") ? route.path : join(above, route.path);
      if (route.children) {
        const element = isShell(route) ? <PreviewFrame /> : route.element;
        return { ...route, element, children: previewRoutes(route.children, path) };
      }
      if (route.index) return route;
      return { ...route, element: <PreviewPage page={PAGES[path] ?? {}}>{route.element}</PreviewPage> };
    });
}

function join(above: string, path = ""): string {
  return [above, path].filter(Boolean).join("/");
}

function isShell({ element }: RouteObject): boolean {
  return typeof element === "object" && element !== null && "type" in element && element.type === Shell;
}

function PreviewFrame() {
  return (
    <Frame
      banner={
        <>
          <strong>Preview.</strong> A recorded sample campaign with sample texts and simulated
          results. What you type stays in this tab and is gone when you load the page again.{" "}
          <a href={INSTALL}>Install Campaign Forge</a>
        </>
      }
    >
      <Outlet />
    </Frame>
  );
}

function PreviewPage({ page, children }: { page: Page; children: ReactNode }) {
  const { works, leftOut } = page;
  const note = page.note ?? (works ? null : "This page shows what was recorded, for reading only.");
  const about = note && (
    <div className="notice">
      <p>
        {note} <a href={INSTALL}>{page.install ?? "Install Campaign Forge to use it."}</a>
      </p>
    </div>
  );
  if (leftOut) {
    return (
      <>
        <PageTitle>{leftOut}</PageTitle>
        {about}
      </>
    );
  }
  return (
    <>
      {about}
      {works ? <div className="works">{children}</div> : <fieldset disabled>{children}</fieldset>}
    </>
  );
}
