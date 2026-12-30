import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  Outlet,
  RouterProvider,
  createRootRoute,
  createRoute,
  createRouter,
  lazyRouteComponent,
} from "@tanstack/react-router";

import "./styles.css";
import { publicPagePaths } from "./lib/public-page-paths";
import { Route as IndexRoute } from "./routes/index";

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
  component: lazyRouteComponent(() => import("./routes/demo"), "PublicDemoPage"),
});

const resultsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: publicPagePaths.results,
  component: lazyRouteComponent(() => import("./routes/results"), "ResultsPage"),
});

const scanNewRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: publicPagePaths.scanNew,
  component: lazyRouteComponent(() => import("./routes/scan.new.pages"), "StaticScanWorkbench"),
});

const dashboardRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: publicPagePaths.dashboard,
  component: lazyRouteComponent(() => import("./routes/dashboard.pages"), "StaticDashboardPage"),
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
