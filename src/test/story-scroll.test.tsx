import { fireEvent, render, screen } from "@testing-library/react";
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
import { ScrollReveal } from "@/components/finish/scroll-reveal";
import { SlicedText } from "@/components/finish/sliced-text";
import { startEditorialMotion } from "@/components/finish/editorial";

beforeAll(() => {
  const shell = vi
    .spyOn(routeTree.options as Pick<RootRouteOptions, "shellComponent">, "shellComponent")
    .mockImplementation(({ children }) => <>{children}</>);
  return () => shell.mockRestore();
});

function mountHome() {
  const router = createRouter({
    routeTree,
    history: createMemoryHistory({ initialEntries: ["/"] }),
    context: { queryClient: new QueryClient({ defaultOptions: { queries: { retry: false } } }) },
  });
  render(<RouterProvider router={router} />);
  return router;
}

describe("Four-chapter landing page storytelling", () => {
  it("renders all four chapters, progress HUD, browser mockup, 404, code editor and scan portal", async () => {
    mountHome();
    expect(await screen.findByText("01 / 04", {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByText("Summer offers")).toBeInTheDocument();
    expect(screen.getByLabelText("404")).toBeInTheDocument();
    expect(screen.getByText("tests/summer-offers.spec.ts")).toBeInTheDocument();
    expect(screen.getByLabelText("Destination domain")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Launch scan" })).toBeInTheDocument();
  });

  it("preserves serif emphasis inside ScrollReveal without word splitting", () => {
    const { container } = render(
      <ScrollReveal>
        <h2>
          Spot every <em>dead end</em> early.
        </h2>
      </ScrollReveal>,
    );
    const em = container.querySelector("em");
    expect(em).not.toBeNull();
    expect(em?.textContent).toBe("dead end");
    // Word splitting removed for performance - children render directly
    expect(container.querySelectorAll(".rb-word").length).toBe(0);
  });

  it("renders SlicedText with clipped horizontal layers", () => {
    const { container } = render(<SlicedText text="404" slices={5} />);
    expect(container.querySelectorAll(".sliced-layer")).toHaveLength(5);
  });

  it("skips editorial motion setup when prefers-reduced-motion is reduce", () => {
    vi.spyOn(window, "matchMedia").mockReturnValue({
      ...window.matchMedia(""),
      matches: true,
    });
    const host = document.createElement("div");
    const cleanup = startEditorialMotion(host);
    expect(typeof cleanup).toBe("function");
    cleanup();
    vi.restoreAllMocks();
  });

  it("launches the workbench from the finale scan portal", async () => {
    const router = mountHome();
    const input = await screen.findByLabelText("Destination domain");
    fireEvent.change(input, { target: { value: "https://approved.example" } });
    fireEvent.click(screen.getByRole("button", { name: "Launch scan" }));
    expect(await screen.findByRole("heading", { name: /New scan/i })).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/scan/new");
  });
});
