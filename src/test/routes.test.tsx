/**
 * Route-level integration tests (Phase 6, objectives 5, 8 and 10).
 *
 * The results page and the dashboard are the two screens that could most easily
 * start lying: one renders a scan report, the other renders statistics. Both are
 * mounted here through a real router, backed by sessions the test creates
 * itself, so the assertions observe the same data path a browser would.
 *
 * `@/lib/mirror-api` is replaced wholesale: it is the only module that pulls in
 * the TanStack Start server-function runtime, which has no meaning in jsdom.
 * Every export is stubbed so the route tree can be imported as-is.
 */

import { fireEvent, render, screen, within } from "@testing-library/react";
import {
  RouterProvider,
  createMemoryHistory,
  createRouter,
  type RootRouteOptions,
} from "@tanstack/react-router";
import { QueryClient } from "@tanstack/react-query";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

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
      backendConfigured: true,
      liveEnabled: false,
      approvedTargets: [],
      limits: { maxDepth: 4, maxPages: 20, maxUrlLength: 2048 },
    },
  })),
  startDemoScan: vi.fn(),
  startDemoRegression: vi.fn(),
  replayDemoSuite: vi.fn(),
  startLiveScan: vi.fn(),
  startLiveCrawl: vi.fn(),
  startLiveRegression: vi.fn(),
  startLiveSimulation: vi.fn(),
}));

import { routeTree } from "@/routeTree.gen";
import { clearHistory, saveRun } from "@/lib/scan-history";
import { makeBug, makeCrawl, makeRun } from "./mirror-fixtures";

beforeAll(() => {
  // jsdom already owns the document. Render the real root providers and
  // matched routes without nesting a second <html> in the test container.
  const shell = vi
    .spyOn(routeTree.options as Pick<RootRouteOptions, "shellComponent">, "shellComponent")
    .mockImplementation(({ children }) => <>{children}</>);
  return () => shell.mockRestore();
});

/** Mount the real router at a location and wait for the first match to paint. */
function mountAt(entry: string) {
  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: [entry] }),
    context: { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false } } }) },
  });
  render(<RouterProvider router={router} />);
  return router;
}

beforeEach(() => {
  clearHistory();
});

describe("MIRROR landing page", () => {
  it("keeps the logo and navigation usable without WebGL", async () => {
    mountAt("/");
    const header = await screen.findByRole("banner");
    const home = within(header).getByRole("link", { name: "MIRROR home" });
    expect(home.querySelector("img")).toHaveAttribute("src", "/mirror.svg");
    expect(screen.queryByRole("button", { name: "Pause sculpture animation" })).toBeNull();
    const toggle = within(header).getByRole("button", { name: "Open navigation" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    const nav = within(screen.getByRole("navigation", { name: "Main navigation" }));
    expect(nav.getByRole("link", { name: "Dashboard" })).toHaveAttribute("href", "/dashboard");
    fireEvent.click(nav.getByRole("link", { name: "Sample report" }));
    expect(await screen.findByText("DEMO REPORT · SAMPLE DATA")).toBeInTheDocument();
  });

  it("hands a private draft to the workbench without putting it in the URL", async () => {
    const router = mountAt("/");
    const draft = "https://fixture.invalid/private?token=local";
    fireEvent.change(await screen.findByLabelText("Website URL"), { target: { value: draft } });
    fireEvent.click(screen.getByRole("button", { name: "Explore MIRROR" }));
    await screen.findByText("No approved target is configured in this environment.");
    fireEvent.click(screen.getByRole("button", { name: /^Live scan/ }));
    expect(await screen.findByLabelText("Website URL")).toHaveValue(draft);
    expect(router.state.location.href).toBe("/scan/new");
    expect(screen.getByRole("button", { name: "Start live scan" })).toBeDisabled();
  });
});

describe("Results page", () => {
  it("renders a stored run from the backend, not sample data", async () => {
    saveRun(makeRun({ id: "run-1", label: "Demonstration · broken-link" }));
    mountAt("/results?run=run-1");

    expect(await screen.findByText("Demonstration · broken-link")).toBeInTheDocument();
    expect(screen.getByText("Reviewed fixture")).toBeInTheDocument();
    expect(screen.queryByText("DEMO REPORT · SAMPLE DATA")).toBeNull();
    expect(screen.queryByText("sample report")).toBeNull();
    // The run says plainly that nothing is persisted.
    expect(
      screen.getByText(/no screenshot or page content is written to disk/i),
    ).toBeInTheDocument();
  });

  it("labels the sample report as sample data when no run was requested", async () => {
    mountAt("/results");

    expect(await screen.findByText("DEMO REPORT · SAMPLE DATA")).toBeInTheDocument();
    expect(screen.getByText("Demo data")).toBeInTheDocument();
    expect(screen.getByText(/No scan produced these numbers/i)).toBeInTheDocument();
    expect(screen.getByText("sample report")).toBeInTheDocument();
  });

  it("says a forgotten run is gone instead of falling back to sample data", async () => {
    mountAt("/results?run=gone-forever");

    expect(await screen.findByText("This run is no longer in memory")).toBeInTheDocument();
    expect(screen.getByText(/requested run · gone-forever/)).toBeInTheDocument();
    expect(screen.queryByText("DEMO REPORT · SAMPLE DATA")).toBeNull();
  });

  it("filters real findings by search text and by severity", async () => {
    const crawl = makeCrawl({
      bugs: [
        makeBug({
          fingerprint: "fp-alpha",
          title: "Alpha link is broken",
          severity: "critical",
          verification: "confirmed",
        }),
        makeBug({
          fingerprint: "fp-beta",
          title: "Beta heading is missing",
          category: "missing_accessible_name",
          severity: "low",
          verification: "suspected",
        }),
      ],
    });
    saveRun(makeRun({ id: "run-2", crawl }));
    mountAt("/results?run=run-2");

    const list = await screen.findByRole("list", { name: "Detected issues" });
    expect(within(list).getAllByRole("button")).toHaveLength(2);
    expect(screen.getByText("2 ISSUES")).toBeInTheDocument();

    fireEvent.change(screen.getByRole("searchbox", { name: "Search issues" }), {
      target: { value: "alpha" },
    });
    expect(within(list).getAllByRole("button")).toHaveLength(1);
    expect(within(list).getByText("Alpha link is broken")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /reset/i }));
    expect(within(list).getAllByRole("button")).toHaveLength(2);

    fireEvent.change(screen.getByLabelText("Severity"), { target: { value: "low" } });
    expect(within(list).getAllByRole("button")).toHaveLength(1);
    expect(within(list).getByText("Beta heading is missing")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Verification"), { target: { value: "confirmed" } });
    expect(screen.getByText(/No issue matches the current filters/)).toBeInTheDocument();
  });

  it("reports an empty run as a real result rather than missing data", async () => {
    saveRun(
      makeRun({
        id: "run-3",
        crawl: makeCrawl({ bugs: [], findings: [], graph: { nodes: [], edges: [] } }),
      }),
    );
    mountAt("/results?run=run-3");

    expect(
      await screen.findByText("The detection engine found nothing to report for this run."),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/The detection engine reported no issues for this run/i),
    ).toBeInTheDocument();
    expect(screen.getByText("No pages discovered yet")).toBeInTheDocument();
    expect(screen.getByText("No regression suite for this run")).toBeInTheDocument();
  });

  it("never claims a regression test ran when the run produced no suite", async () => {
    saveRun(makeRun({ id: "run-4" }));
    mountAt("/results?run=run-4");

    expect(await screen.findByText("No regression suite for this run")).toBeInTheDocument();
    expect(screen.queryByText(/passed on the corrected fixture/i)).toBeNull();
    expect(screen.queryByText("Passed")).toBeNull();
  });
});

describe("Dashboard", () => {
  it("shows no numbers at all before a scan has run", async () => {
    mountAt("/dashboard");

    expect(await screen.findByText("No scans in this session yet")).toBeInTheDocument();
    expect(screen.queryByText("Total scans")).toBeNull();
  });

  it("counts only the runs this session actually performed", async () => {
    saveRun(makeRun({ id: "run-1" }));
    mountAt("/dashboard");

    expect(await screen.findByText("Total scans")).toBeInTheDocument();
    expect(screen.getByText("Real runs")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /clear session history/i })).toBeInTheDocument();
    expect(screen.getByText("1 OF 1 SHOWN")).toBeInTheDocument();
    expect(screen.getByText("fixture.mirror.test")).toBeInTheDocument();
  });

  it("keeps sample data behind an explicit, labelled tab", async () => {
    saveRun(makeRun({ id: "run-1" }));
    mountAt("/dashboard");

    fireEvent.click(await screen.findByRole("button", { name: "Sample data" }));

    expect(screen.getByText("Demo data")).toBeInTheDocument();
    expect(
      screen.getByText(/Illustrative numbers for exploring the interface/i),
    ).toBeInTheDocument();
    expect(screen.getAllByText("SAMPLE DATA").length).toBeGreaterThan(0);
    expect(screen.queryByText("Real runs")).toBeNull();
  });

  it("clears the session history on request", async () => {
    saveRun(makeRun({ id: "run-1" }));
    mountAt("/dashboard");

    fireEvent.click(await screen.findByRole("button", { name: /clear session history/i }));

    expect(await screen.findByText("No scans in this session yet")).toBeInTheDocument();
  });

  it("offers both a desktop and a mobile workspace navigation", async () => {
    mountAt("/dashboard");

    expect(
      await screen.findByRole("navigation", { name: "Workspace navigation" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("navigation", { name: "Mobile workspace navigation" }),
    ).toBeInTheDocument();
  });
});
