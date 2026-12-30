import { QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { type DataRouter, Link, Navigate, type RouteObject, RouterProvider } from "react-router";
import { createQueryClient } from "./api/queries";
import { Shell } from "./components/Shell";
import { Notice, PageTitle } from "./components/ui";
import { AudiencePage, NewAudience } from "./pages/Audience";
import { Audiences } from "./pages/Audiences";
import { BrandPage, NewBrand } from "./pages/Brand";
import { BrandCheckPage } from "./pages/BrandCheck";
import { Brands } from "./pages/Brands";
import { Brief } from "./pages/Brief";
import { Calendar } from "./pages/Calendar";
import { CampaignFrame } from "./pages/Campaign";
import { Campaigns } from "./pages/Campaigns";
import { ContentPage } from "./pages/Content";
import { ContentList } from "./pages/ContentList";
import { DeliveriesPage } from "./pages/Deliveries";
import { Facts } from "./pages/Facts";
import { History } from "./pages/History";
import { Join } from "./pages/Join";
import { Launch } from "./pages/Launch";
import { Login } from "./pages/Login";
import { Plan } from "./pages/Plan";
import { Results } from "./pages/Results";
import { RunPage } from "./pages/Run";
import { Runs } from "./pages/Runs";
import { RunStepPage } from "./pages/RunStep";
import { SettingsPage } from "./pages/Settings";
import { StrategyPage } from "./pages/Strategy";

export const routes: RouteObject[] = [
  { path: "/login", element: <Login /> },
  { path: "/join", element: <Join /> },
  {
    element: <Shell />,
    children: [
      { path: "/", element: <Campaigns /> },
      { path: "/audiences", element: <Audiences /> },
      { path: "/audiences/new", element: <NewAudience /> },
      { path: "/audiences/:audienceId", element: <AudiencePage /> },
      { path: "/brands", element: <Brands /> },
      { path: "/brands/new", element: <NewBrand /> },
      { path: "/brands/:brandId", element: <BrandPage /> },
      {
        path: "/campaigns/:id",
        element: <CampaignFrame />,
        errorElement: <Broken />,
        children: [
          { index: true, element: <Navigate to="content" replace /> },
          { path: "brief", element: <Brief /> },
          { path: "plan", element: <Plan /> },
          { path: "facts", element: <Facts /> },
          { path: "strategy", element: <StrategyPage /> },
          { path: "launch", element: <Launch /> },
          { path: "history", element: <History /> },
          { path: "content", element: <ContentList /> },
          { path: "content/brand-check", element: <BrandCheckPage /> },
          { path: "content/:itemId", element: <ContentPage /> },
          { path: "calendar", element: <Calendar /> },
          { path: "results", element: <Results /> },
        ],
      },
      { path: "/runs", element: <Runs />, errorElement: <Broken /> },
      { path: "/runs/:id", element: <RunPage />, errorElement: <Broken /> },
      { path: "/runs/:id/steps/:stepId", element: <RunStepPage />, errorElement: <Broken /> },
      { path: "/settings", element: <SettingsPage />, errorElement: <Broken /> },
      { path: "/deliveries", element: <DeliveriesPage />, errorElement: <Broken /> },
      { path: "/webhook", element: <Navigate to="/deliveries" replace /> },
      { path: "*", element: <NotFound /> },
    ],
  },
];

export function App({ router }: { router: DataRouter }) {
  const [client] = useState(createQueryClient);
  return (
    <QueryClientProvider client={client}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}

function NotFound() {
  return (
    <>
      <PageTitle>Page not found</PageTitle>
      <p>
        There is nothing at this address. <Link to="/">See your campaigns</Link>
      </p>
    </>
  );
}

function Broken() {
  return (
    <Notice
      kind="error"
      title="This page stopped working"
      actions={<a href={window.location.pathname}>Load it again</a>}
    >
      This is a defect in the app. Everything that was saved is safe.
    </Notice>
  );
}
