import { render, screen } from "@testing-library/react";
import {
  RouterProvider,
  createMemoryHistory,
  createRouter,
  type RootRouteOptions,
} from "@tanstack/react-router";
import { QueryClient } from "@tanstack/react-query";
import { beforeAll, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/mirror-api", () => ({
  fetchHealth: vi.fn(async () => ({
    ok: true,
    data: { status: "ok", service: "mirror", version: "0" },
  })),
  fetchDemoFixtures: vi.fn(async () => ({
    ok: true,
    data: { fixtures: ["buggy", "corrected"], cases: [] },
  })),
  fetchScannerConfig: vi.fn(async () => ({
    ok: true,
    data: {
      backendConfigured: false,
      liveEnabled: false,
      approvedTargets: [],
      limits: { maxDepth: 4, maxPages: 20, maxUrlLength: 2048 },
    },
  })),
  startDemoScan: vi.fn(),
  startDemoPersona: vi.fn(),
  startDemoRegression: vi.fn(),
  replayDemoSuite: vi.fn(),
  startLiveScan: vi.fn(),
  startLiveCrawl: vi.fn(),
  startLiveRegression: vi.fn(),
  startLiveSimulation: vi.fn(),
  listSites: vi.fn(),
  addSite: vi.fn(),
  revokeSite: vi.fn(),
  inspectSite: vi.fn(),
  listDynamicSites: vi.fn(),
  registerDynamicSite: vi.fn(),
  startDynamicVerification: vi.fn(),
  completeDynamicVerification: vi.fn(),
  revokeDynamicSite: vi.fn(),
  inspectDynamicSite: vi.fn(),
}));

import { routeTree } from "@/routeTree.gen";
import * as mirrorApi from "@/lib/mirror-api";

beforeAll(() => {
  const shell = vi
    .spyOn(routeTree.options as Pick<RootRouteOptions, "shellComponent">, "shellComponent")
    .mockImplementation(({ children }) => <>{children}</>);
  return () => shell.mockRestore();
});

describe("Public recruiter demonstration (/demo)", () => {
  it("renders an illustrative report without calling private backend APIs", async () => {
    const router = createRouter({
      routeTree,
      history: createMemoryHistory({ initialEntries: ["/demo"] }),
      context: { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false } } }) },
    });
    render(<RouterProvider router={router} />);

    expect(await screen.findByText("Public Recruiter Demonstration")).toBeInTheDocument();
    expect(screen.getByText(/Isolated from private scanner/i)).toBeInTheDocument();
    expect(screen.getByText("mirror-regression.spec.ts")).toBeInTheDocument();
    expect(screen.getByText("Example Playwright regression test")).toBeInTheDocument();
    expect(screen.queryByText(/corrected passed|verified against/i)).not.toBeInTheDocument();

    expect(mirrorApi.listSites).not.toHaveBeenCalled();
    expect(mirrorApi.listDynamicSites).not.toHaveBeenCalled();
    expect(mirrorApi.startLiveScan).not.toHaveBeenCalled();
  });
});
