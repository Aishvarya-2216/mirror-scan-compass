import type { QueryClient } from "@tanstack/react-query";
import {
  Outlet,
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
  lazyRouteComponent,
} from "@tanstack/react-router";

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

export function createPagesRouter(queryClient: QueryClient, prerender = false) {
  const basepath = import.meta.env.BASE_URL;
  return createRouter({
    routeTree: staticRouteTree,
    basepath,
    context: { queryClient },
    ...(prerender && {
      history: createMemoryHistory({ initialEntries: [basepath] }),
      isServer: true,
    }),
  });
}
