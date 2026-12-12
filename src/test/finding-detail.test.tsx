/**
 * Tests for the finding detail view (`src/components/finding-detail.tsx`).
 *
 * The view must show exactly what the detection engine reported: nothing
 * invented, absent sections omitted rather than filled, and everything that
 * came out of a scanned page treated as untrusted.
 */

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { FindingDetail } from "@/components/finding-detail";
import { PNG_BASE64, TARGET, makeBug, makeCrawl } from "./mirror-fixtures";

describe("FindingDetail", () => {
  it("renders the fields the detection engine produced", () => {
    const bug = makeBug({
      title: "Footer link resolves to a published page",
      description: "The crawler observed a 404 on a link the page renders.",
      remediation: "Republish the campaign page.",
    });
    render(<FindingDetail bug={bug} />);

    expect(screen.getByText("Footer link resolves to a published page")).toBeInTheDocument();
    expect(screen.getByText("The crawler observed a 404 on a link the page renders.")).toBeInTheDocument();
    expect(screen.getByText("Broken link")).toBeInTheDocument();
    expect(screen.getByText("Confirmed")).toBeInTheDocument();
    expect(screen.getByText("High confidence")).toBeInTheDocument();
    expect(screen.getByText("Republish the campaign page.")).toBeInTheDocument();
    expect(screen.getByText("Reproduction steps")).toBeInTheDocument();
    expect(screen.getByText("Evidence")).toBeInTheDocument();
    expect(screen.getByText("Expected")).toBeInTheDocument();
    expect(screen.getByText("Actual")).toBeInTheDocument();
  });

  it("does not display an invented dimension for an incomplete viewport", () => {
    render(<FindingDetail bug={makeBug({ viewport: { width: 390 } })} />);
    expect(screen.getByText("not recorded")).toBeInTheDocument();
    expect(screen.queryByText(/390 ×/)).toBeNull();
  });

  it("links the affected page safely, or not at all when the URL is hostile", () => {
    const { unmount } = render(<FindingDetail bug={makeBug({ url: `${TARGET}products` })} />);
    const link = screen.getByRole("link", { name: /products/ });
    expect(link).toHaveAttribute("href", `${TARGET}products`);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link.getAttribute("rel")).toContain("noreferrer");
    unmount();

    render(<FindingDetail bug={makeBug({ url: "javascript:alert(1)" })} />);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getByText("javascript:alert(1)")).toBeInTheDocument();
  });

  it("renders untrusted website text as text", () => {
    const { container } = render(<FindingDetail bug={makeBug({ title: '<img src=x onerror="alert(1)">' })} />);
    expect(screen.getByText('<img src=x onerror="alert(1)">')).toBeInTheDocument();
    expect(container.querySelectorAll("img")).toHaveLength(0);
  });

  it("omits a section the engine had no evidence for", () => {
    render(
      <FindingDetail
        bug={makeBug({ repro_steps: [], evidence: [], remediation: "", expected: null, actual: null, occurrences: 1 })}
      />,
    );
    expect(screen.queryByText("Reproduction steps")).not.toBeInTheDocument();
    expect(screen.queryByText("Evidence")).not.toBeInTheDocument();
    expect(screen.queryByText("Suggested remediation")).not.toBeInTheDocument();
    expect(screen.queryByText("Expected")).not.toBeInTheDocument();
  });

  it("lists only the JavaScript errors and failed requests the crawl captured", () => {
    const crawl = makeCrawl();
    const page = crawl.pages[1]!;
    const { unmount } = render(<FindingDetail bug={makeBug()} />);
    expect(screen.queryByText("JavaScript errors observed")).not.toBeInTheDocument();
    expect(screen.queryByText("Network failures observed")).not.toBeInTheDocument();
    unmount();

    render(<FindingDetail bug={makeBug()} page={page} />);
    expect(screen.getByText("JavaScript errors observed")).toBeInTheDocument();
    expect(screen.getByText(page.javascript_errors[0]!)).toBeInTheDocument();
    expect(screen.getByText("Network failures observed")).toBeInTheDocument();
    const request = page.failed_requests[0]!;
    const failure = screen.getByText(`${request.method} ${request.url}`, { selector: "li" });
    expect(failure).toHaveTextContent(`${request.status_code} ${request.method} ${request.url}`);
  });

  it("renders a real viewport capture and says so when there is none", () => {
    const withCapture = render(<FindingDetail bug={makeBug()} screenshot={PNG_BASE64} screenshotCaption="Buggy fixture capture" />);
    const image = screen.getByRole("img", { name: /Viewport capture of/ });
    expect(image).toHaveAttribute("src", `data:image/png;base64,${PNG_BASE64}`);
    expect(screen.getByText("Buggy fixture capture")).toBeInTheDocument();
    withCapture.unmount();

    const withoutCapture = render(<FindingDetail bug={makeBug()} />);
    expect(withoutCapture.container.querySelector("img")).toBeNull();
    expect(screen.getByText(/No screenshot for this run/)).toBeInTheDocument();
  });

  it("refuses a payload that is not a PNG", () => {
    const { container } = render(<FindingDetail bug={makeBug()} screenshot={"PHN2ZyBvbmxvYWQ9YWxlcnQoMSk+"} />);
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText(/No screenshot for this run/)).toBeInTheDocument();
  });

  it("shows an occurrence count only when the same finding recurred", () => {
    const { unmount } = render(<FindingDetail bug={makeBug({ occurrences: 1 })} />);
    expect(screen.queryByText("Occurrences")).not.toBeInTheDocument();
    unmount();

    render(<FindingDetail bug={makeBug({ occurrences: 3 })} />);
    expect(screen.getByText("Occurrences")).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();
  });
});
