/**
 * The New Scan workbench (Phase 6, objectives 3 and 4).
 *
 * Two things are being protected here: the workbench only asks the backend for
 * what the backend supports, and the demonstration and live paths stay
 * separated — a demonstration run must never reach a live endpoint, and an
 * unapproved origin must never become a live request.
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({
  fetchHealth: vi.fn(),
  fetchDemoFixtures: vi.fn(),
  fetchScannerConfig: vi.fn(),
  startDemoScan: vi.fn(),
  startDemoPersona: vi.fn(),
  startDemoRegression: vi.fn(),
  replayDemoSuite: vi.fn(),
  startLiveScan: vi.fn(),
  startLiveCrawl: vi.fn(),
  startLiveRegression: vi.fn(),
  startLiveSimulation: vi.fn(),
}));

vi.mock("@/lib/mirror-api", () => api);

import { ScanWorkbench } from "@/components/scan-workbench";
import type { ScannerConfig } from "@/lib/mirror-backend";
import { clearHistory, lastRunId } from "@/lib/scan-history";
import { TARGET, makeBug, makeCrawl, makeSuite } from "./mirror-fixtures";

const FIXTURES = {
  fixtures: ["buggy", "corrected"] as const,
  cases: [
    { name: "broken-link", description: "A link points at a page that answers 404.", path: "/broken-link.html", device: "desktop", reproduce: ["broken_link"] },
    { name: "mobile-overflow", description: "The layout is wider than the phone viewport.", path: "/mobile-overflow.html", device: "mobile", reproduce: ["mobile_overflow"] },
  ],
};

function config(over: Partial<ScannerConfig> = {}): ScannerConfig {
  return { backendConfigured: true, liveEnabled: false, approvedTargets: [], limits: { maxDepth: 4, maxPages: 20, maxUrlLength: 2048 }, ...over };
}

beforeEach(() => {
  clearHistory();
  vi.clearAllMocks();
  api.fetchDemoFixtures.mockResolvedValue({ ok: true, data: FIXTURES });
  api.fetchScannerConfig.mockResolvedValue({ ok: true, data: config() });
  api.startDemoScan.mockResolvedValue({ ok: true, data: { fixture: "buggy", crawl: makeCrawl(), screenshot_base64: "", duration_ms: 900 } });
  api.startDemoRegression.mockResolvedValue({ ok: true, data: { fixture: "buggy", start_url: TARGET, bugs: [makeBug()], suite: makeSuite(), duration_ms: 12 } });
  api.startLiveCrawl.mockResolvedValue({ ok: true, data: makeCrawl() });
  api.startLiveRegression.mockResolvedValue({ ok: true, data: makeSuite() });
});

describe("ScanWorkbench — demonstration mode", () => {
  it("runs the reviewed fixture and only ever calls the demonstration endpoints", async () => {
    const onCompleted = vi.fn();
    render(<ScanWorkbench onCompleted={onCompleted} />);

    await screen.findByLabelText("Case");
    fireEvent.click(screen.getByRole("button", { name: /run demonstration scan/i }));

    await waitFor(() => expect(onCompleted).toHaveBeenCalledTimes(1));

    const body = { fixture: "buggy", path: "/broken-link.html", max_depth: 2, max_pages: 10, include_screenshot: true };
    expect(api.startDemoScan).toHaveBeenCalledWith({ data: { ...body, include_regression: true }, signal: expect.any(AbortSignal) });
    expect(api.startDemoRegression).toHaveBeenCalledWith({ data: body, signal: api.startDemoScan.mock.calls[0]![0].signal });
    expect(api.startLiveCrawl).not.toHaveBeenCalled();
    expect(api.startLiveRegression).not.toHaveBeenCalled();
    expect(api.startLiveSimulation).not.toHaveBeenCalled();

    expect(String(onCompleted.mock.calls[0]![0])).toMatch(/^demo-/);
    expect(lastRunId()).toMatch(/^demo-/);
  });

  it("requests the corrected tree, and says no external website is contacted", async () => {
    const onCompleted = vi.fn();
    render(<ScanWorkbench onCompleted={onCompleted} />);

    await screen.findByLabelText("Case");
    expect(screen.getByText(/No external website is contacted/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Corrected tree/ }));
    fireEvent.click(screen.getByRole("button", { name: /run demonstration scan/i }));

    await waitFor(() => expect(api.startDemoScan).toHaveBeenCalledTimes(1));
    expect(api.startDemoScan.mock.calls[0]![0].data.fixture).toBe("corrected");
  });

  it("passes the screenshot choice through to the backend instead of assuming one", async () => {
    const onCompleted = vi.fn();
    render(<ScanWorkbench onCompleted={onCompleted} />);

    await screen.findByLabelText("Case");
    fireEvent.click(screen.getByRole("checkbox", { name: /Capture a viewport screenshot/i }));
    fireEvent.click(screen.getByRole("button", { name: /run demonstration scan/i }));

    await waitFor(() => expect(api.startDemoScan).toHaveBeenCalledTimes(1));
    expect(api.startDemoScan.mock.calls[0]![0].data.include_screenshot).toBe(false);
  });
});

describe("ScanWorkbench — live mode", () => {
  it("keeps live scanning turned off when the environment approves no target", async () => {
    render(<ScanWorkbench onCompleted={vi.fn()} />);

    await screen.findByLabelText("Case");
    fireEvent.click(screen.getByRole("button", { name: /^Live scan/ }));

    expect(await screen.findByText("Live scanning is disabled")).toBeInTheDocument();
    expect(screen.getByText(/no approved target origin/i)).toBeInTheDocument();
  });

  it("refuses an unapproved origin before making any request", async () => {
    api.fetchScannerConfig.mockResolvedValue({ ok: true, data: config({ liveEnabled: true, approvedTargets: [TARGET] }) });
    const { container } = render(<ScanWorkbench onCompleted={vi.fn()} />);

    await screen.findByLabelText("Case");
    fireEvent.click(screen.getByRole("button", { name: /^Live scan/ }));

    const form = container.querySelector("form")!;
    fireEvent.change(await screen.findByLabelText("Website URL"), { target: { value: "https://elsewhere.example/" } });
    fireEvent.submit(form);

    expect(await screen.findByText(/not approved for live scanning/i)).toBeInTheDocument();
    expect(api.startLiveCrawl).not.toHaveBeenCalled();
  });

  it("refuses an invalid address before making any request", async () => {
    api.fetchScannerConfig.mockResolvedValue({ ok: true, data: config({ liveEnabled: true, approvedTargets: [TARGET] }) });
    const { container } = render(<ScanWorkbench onCompleted={vi.fn()} />);

    await screen.findByLabelText("Case");
    fireEvent.click(screen.getByRole("button", { name: /^Live scan/ }));

    const form = container.querySelector("form")!;
    fireEvent.change(await screen.findByLabelText("Website URL"), { target: { value: "not a url" } });
    fireEvent.submit(form);

    expect(await screen.findByText(/Enter a valid http or https website address/i)).toBeInTheDocument();
    expect(api.startLiveCrawl).not.toHaveBeenCalled();
  });

  it("runs an approved target only after the permission flag is confirmed", async () => {
    api.fetchScannerConfig.mockResolvedValue({ ok: true, data: config({ liveEnabled: true, approvedTargets: ["https://fixture.mirror.test"] }) });
    const onCompleted = vi.fn();
    render(<ScanWorkbench onCompleted={onCompleted} />);

    await screen.findByLabelText("Case");
    fireEvent.click(screen.getByRole("button", { name: /^Live scan/ }));

    const submit = screen.getByRole("button", { name: /start live scan/i });
    expect(submit).toBeDisabled();

    fireEvent.change(await screen.findByLabelText("Website URL"), { target: { value: "https://fixture.mirror.test/" } });
    expect(submit).toBeDisabled();

    fireEvent.click(screen.getByRole("checkbox", { name: /Permission confirmed/i }));
    await waitFor(() => expect(submit).toBeEnabled());

    fireEvent.click(submit);
    await waitFor(() => expect(onCompleted).toHaveBeenCalledTimes(1));

    expect(api.startLiveCrawl).toHaveBeenCalledWith({
      signal: expect.any(AbortSignal),
      data: { url: "https://fixture.mirror.test/", permission_confirmed: true, max_depth: 2, max_pages: 10, include_regression: true },
    });
    expect(api.startDemoScan).not.toHaveBeenCalled();
    expect(api.startDemoRegression).not.toHaveBeenCalled();
    expect(String(onCompleted.mock.calls[0]![0])).toMatch(/^live-/);
  });
});

it("uses the bundled suite and sends only a persona name to the reviewed practice fixture", async () => {
  const onCompleted = vi.fn();
  api.startDemoScan.mockResolvedValue({ ok: true, data: { fixture: "buggy", crawl: makeCrawl(), suite: makeSuite(), screenshot_base64: "", duration_ms: 500 } });
  api.startDemoPersona.mockResolvedValue({ ok: false, error: { kind: "busy", status: 429, message: "Busy" } });
  render(<ScanWorkbench onCompleted={onCompleted} />);
  fireEvent.change(await screen.findByLabelText("Practice journey"), { target: { value: "keyboard" } });
  fireEvent.click(screen.getByRole("button", { name: /run demonstration scan/i }));
  await waitFor(() => expect(onCompleted).toHaveBeenCalledOnce());
  expect(api.startDemoPersona).toHaveBeenCalledWith({ data: { persona: "keyboard" }, signal: expect.any(AbortSignal) });
  expect(api.startDemoRegression).not.toHaveBeenCalled();
  expect(api.startLiveSimulation).not.toHaveBeenCalled();
});

it("cancels pending requests before any subsequent calls or history writes", async () => {
  let finish!: (data: unknown) => void;
  api.startDemoScan.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
  const onCompleted = vi.fn();
  render(<ScanWorkbench onCompleted={onCompleted} />);
  await screen.findByLabelText("Case");
  fireEvent.click(screen.getByRole("button", { name: /run demonstration scan/i }));
  fireEvent.click(await screen.findByRole("button", { name: /cancel and stop waiting/i }));
  expect(api.startDemoScan.mock.calls[0]![0].signal.aborted).toBe(true);
  finish({ ok: true, data: { crawl: makeCrawl() } });
  await screen.findByText(/run was cancelled/i);
  expect(api.startDemoRegression).not.toHaveBeenCalled();
  expect(lastRunId()).toBeNull();
  expect(onCompleted).not.toHaveBeenCalled();
});
