/**
 * Tests for the shared presentational pieces (`src/components/mirror-bits.tsx`).
 *
 * Two of these carry real weight: `ErrorNotice` is where a failure keeps its
 * specific meaning (offline is not the same as not-permitted), and
 * `DownloadButton` is how a generated regression test actually leaves the app.
 */

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  CodeBlock,
  CopyButton,
  DemoDataBadge,
  DownloadButton,
  EmptyState,
  ErrorNotice,
  KeyValueRow,
  LiveBadge,
  LoadingBlock,
  SeverityBadge,
  VerificationBadge,
} from "@/components/mirror-bits";

describe("badges", () => {
  it("labels sample content so it can never pass as a scan result", () => {
    render(<DemoDataBadge />);
    expect(screen.getByText("Demo data")).toBeInTheDocument();
  });

  it("labels a live scan", () => {
    render(<LiveBadge />);
    expect(screen.getByText("Live scan")).toBeInTheDocument();
  });

  it("repeats the engine's severity and verification wording", () => {
    render(
      <>
        <SeverityBadge severity="critical" />
        <VerificationBadge verification="confirmed" />
        <VerificationBadge verification="suspected" />
      </>,
    );
    expect(screen.getByText("Critical")).toBeInTheDocument();
    expect(screen.getByText("Confirmed")).toBeInTheDocument();
    expect(screen.getByText("Suspected")).toBeInTheDocument();
  });
});

describe("ErrorNotice", () => {
  it("gives every failure kind its own heading", () => {
    const cases = [
      { kind: "offline", title: "Scanner offline" },
      { kind: "timeout", title: "Scanner timed out" },
      { kind: "busy", title: "Scanner busy" },
      { kind: "rejected", title: "Not permitted" },
      { kind: "cancelled", title: "Cancelled" },
      { kind: "invalid", title: "Scan failed" },
    ] as const;

    for (const entry of cases) {
      const { unmount } = render(
        <ErrorNotice error={{ kind: entry.kind, status: 0, message: `reason for ${entry.kind}` }} />,
      );
      expect(screen.getByRole("alert")).toBeInTheDocument();
      expect(screen.getByText(entry.title)).toBeInTheDocument();
      expect(screen.getByText(`reason for ${entry.kind}`)).toBeInTheDocument();
      unmount();
    }
  });

  it("offers a retry only when the caller can actually retry", () => {
    const onRetry = vi.fn();
    const { unmount } = render(<ErrorNotice error={{ kind: "offline", status: 0, message: "unreachable" }} />);
    expect(screen.queryByRole("button", { name: /retry/i })).not.toBeInTheDocument();
    unmount();

    render(<ErrorNotice error={{ kind: "offline", status: 0, message: "unreachable" }} onRetry={onRetry} />);
    fireEvent.click(screen.getByRole("button", { name: /retry/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});

describe("states", () => {
  it("announces a loading state to assistive technology", () => {
    render(<LoadingBlock label="Scanning the fixture" hint="Chromium is collecting evidence." />);
    expect(screen.getByRole("status")).toHaveTextContent("Scanning the fixture");
  });

  it("explains an empty state instead of drawing a placeholder result", () => {
    render(
      <EmptyState
        icon={<span aria-hidden="true">·</span>}
        title="No pages discovered yet"
        description="The crawler has not reported any pages for this run."
        action={<button type="button">Run a demonstration scan</button>}
      />,
    );
    expect(screen.getByText("No pages discovered yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /run a demonstration scan/i })).toBeInTheDocument();
  });
});

describe("evidence rendering", () => {
  it("shows a key/value row verbatim", () => {
    render(<KeyValueRow label="Requests" value="7" mono />);
    expect(screen.getByText("Requests")).toBeInTheDocument();
    expect(screen.getByText("7")).toBeInTheDocument();
  });

  it("renders generated source as text, never as markup", () => {
    render(<CodeBlock filename="regression-1.spec.ts" code='const title = "<b>xss</b>";' meta="TypeScript" />);
    expect(screen.getByText("regression-1.spec.ts")).toBeInTheDocument();
    expect(screen.getByText('const title = "<b>xss</b>";')).toBeInTheDocument();
  });
});

describe("CopyButton", () => {
  const writeText = vi.fn(() => Promise.resolve());

  beforeEach(() => {
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    writeText.mockClear();
  });

  it("copies the generated code and confirms it", async () => {
    render(<CopyButton text='test("x", async () => {});' label="Copy code" />);
    fireEvent.click(screen.getByRole("button", { name: /copy code/i }));
    await waitFor(() => expect(screen.getByText("Copied")).toBeInTheDocument());
    expect(writeText).toHaveBeenCalledWith('test("x", async () => {});');
  });

  it("reports a failed copy instead of pretending it worked", async () => {
    writeText.mockRejectedValueOnce(new Error("denied"));
    render(<CopyButton text="x" />);
    fireEvent.click(screen.getByRole("button", { name: /^copy$/i }));
    await waitFor(() => expect(screen.getByText("Copy failed")).toBeInTheDocument());
  });
});

describe("DownloadButton", () => {
  // Read the actual bytes of jsdom's Blob, which does not implement Blob.text().
  function readDownload(blob: Blob) {
    return new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result));
      reader.onerror = () => reject(reader.error);
      reader.readAsText(blob);
    });
  }

  let captured: Blob | null = null;
  const createObjectURL = vi.fn((value: Blob) => {
    captured = value;
    return "blob:mirror-mock";
  });
  const revokeObjectURL = vi.fn();

  beforeEach(() => {
    captured = null;
    createObjectURL.mockClear();
    revokeObjectURL.mockClear();
    Object.defineProperty(URL, "createObjectURL", { configurable: true, writable: true, value: createObjectURL });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, writable: true, value: revokeObjectURL });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("exports the generated Playwright spec with the right name and media type", async () => {
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<DownloadButton filename="regression-1.spec.ts" content='test("x", async () => {});' mime="text/typescript" label="Download .spec.ts" />);
    fireEvent.click(screen.getByRole("button", { name: /download \.spec\.ts/i }));

    expect(click).toHaveBeenCalledTimes(1);
    expect(createObjectURL).toHaveBeenCalledTimes(1);
    expect(captured).not.toBeNull();
    expect(captured!.type).toBe("text/typescript;charset=utf-8");
    await expect(readDownload(captured!)).resolves.toBe('test("x", async () => {});');
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:mirror-mock");
  });

  it("exports the JSON form of a test as valid JSON", async () => {
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<DownloadButton filename="regression-1.json" content={JSON.stringify({ test_id: "regression-1" }, null, 2)} mime="application/json" label="JSON" />);
    fireEvent.click(screen.getByRole("button", { name: /^json$/i }));
    expect(captured!.type).toBe("application/json;charset=utf-8");
    expect(JSON.parse(await readDownload(captured!))).toEqual({ test_id: "regression-1" });
  });
});
