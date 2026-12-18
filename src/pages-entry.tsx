import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  Outlet,
  RouterProvider,
  createRootRoute,
  createRoute,
  createRouter,
} from "@tanstack/react-router";

import "./styles.css";
import { publicPagePaths } from "./lib/public-page-paths";
import { Route as IndexRoute } from "./routes/index";
import { Route as DemoRoute } from "./routes/demo";
import { Route as ResultsRoute } from "./routes/results";
import { Route as ScanNewRoute } from "./routes/scan.new.pages";
import { Route as DashboardRoute } from "./routes/dashboard.pages";

const rootRoute = createRootRoute({
  component: () => <Outlet />,
});

const indexRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: IndexRoute.options.component!,
});

const demoRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: publicPagePaths.demo,
  component: DemoRoute.options.component!,
});

const resultsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: publicPagePaths.results,
  component: ResultsRoute.options.component!,
});

const scanNewRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: publicPagePaths.scanNew,
  component: ScanNewRoute.options.component!,
});

const dashboardRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: publicPagePaths.dashboard,
  component: DashboardRoute.options.component!,
});

const staticRouteTree = rootRoute.addChildren([
  indexRoute,
  demoRoute,
  resultsRoute,
  scanNewRoute,
  dashboardRoute,
]);

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false } },
});

const router = createRouter({
  routeTree: staticRouteTree,
  basepath: "/mirror-scan-compass",
  context: { queryClient },
});

const rootEl = document.getElementById("root");
if (rootEl) {
  createRoot(rootEl).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </StrictMode>,
  );
}
