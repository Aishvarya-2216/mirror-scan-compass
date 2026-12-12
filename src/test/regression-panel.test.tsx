/**
 * Regression testing interface (Phase 6, objective 7).
 *
 * The one thing these tests exist to protect: MIRROR must never describe a
 * regression test as executed unless the backend reported a real execution.
 * Generated Playwright source is data, not evidence of a pass, so the panel has
 * to say "Not run" until `replay` arrives.
 */

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { RegressionPanel, ReplaySummary } from "@/components/regression-panel";
import { makeBug, makeGeneratedTest, makeReplay, makeSuite } from "./mirror-fixtures";

describe("RegressionPanel", () => {
  it("says the tests were not run when no replay was reported", () => {
    render(<RegressionPanel suite={makeSuite()} />);

    expect(screen.getByText(/Not run in this session/i)).toBeInTheDocument();
    expect(screen.getByText(/Generated code on its own is not evidence that a test passes/i)).toBeInTheDocument();
    expect(screen.queryByText(/reproduced the bug/i)).toBeNull();
  });

  it("explains that an unsupported finding was never executed", () => {
    const unsupported = makeGeneratedTest({
      test_id: "regression-2",
      title: "Focus never becomes visible",
      category: "invisible_focus",
      generation_status: "unsupported",
      playwright_source: "",
      unsupported_conditions: ["A CSS focus ring cannot be asserted from a locator alone."],
    });
    render(<RegressionPanel suite={makeSuite({ tests: [unsupported], generated: 0, unsupported: 1 })} />);

    expect(screen.getByText("Unsupported")).toBeInTheDocument();
    expect(screen.getByText(/Why this finding is not covered/i)).toBeInTheDocument();
    expect(screen.getByText(/A CSS focus ring cannot be asserted from a locator alone/i)).toBeInTheDocument();
    expect(screen.getByText(/Nothing was executed/i)).toBeInTheDocument();
    expect(screen.getByText(/No Playwright source was exported for this test/i)).toBeInTheDocument();
    expect(screen.queryByText(/Not run in this session/i)).toBeNull();
  });

  it("renders real buggy and corrected outcomes from a backend replay", () => {
    render(<RegressionPanel suite={makeSuite()} replay={makeReplay()} bugs={[makeBug()]} />);

    expect(screen.getByText("Buggy fixture")).toBeInTheDocument();
    expect(screen.getByText("Corrected fixture")).toBeInTheDocument();
    expect(screen.getByText("Failed")).toBeInTheDocument();
    expect(screen.getByText("Passed")).toBeInTheDocument();
    expect(screen.getByText("Failed assertion")).toBeInTheDocument();
    expect(screen.getByText("expect(response.ok())")).toBeInTheDocument();
    expect(screen.getByText("The destination answered 404.")).toBeInTheDocument();
    expect(screen.getByText("0 / 1 passed")).toBeInTheDocument();
    expect(screen.getByText("1 / 1 passed")).toBeInTheDocument();
    expect(screen.getByText(/real executions reported by the backend's replay engine/i)).toBeInTheDocument();
    expect(screen.queryByText(/Not run in this session/i)).toBeNull();
    expect(screen.getByText(/Findings this suite was built from/i)).toBeInTheDocument();
  });

  it("surfaces console errors and failed requests from a replay outcome", () => {
    const replay = makeReplay();
    const entry = replay.entries[0]!;
    const withFailures = {
      ...replay,
      entries: [
        {
          ...entry,
          buggy: {
            ...entry.buggy,
            console_errors: ["TypeError: null is not an object"],
            failed_requests: ["GET /img/hero.png -> 404"],
          },
        },
      ],
    };
    render(<RegressionPanel suite={makeSuite()} replay={withFailures} />);

    expect(screen.getByText("Console errors")).toBeInTheDocument();
    expect(screen.getByText("TypeError: null is not an object")).toBeInTheDocument();
    expect(screen.getByText("Failed requests")).toBeInTheDocument();
    expect(screen.getByText("GET /img/hero.png -> 404")).toBeInTheDocument();
  });

  it("offers the generated spec and JSON export for a supported test", () => {
    const suite = makeSuite();
    render(<RegressionPanel suite={suite} />);

    expect(screen.getByRole("button", { name: /Download \.spec\.ts/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^JSON$/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Copy code/i })).toBeInTheDocument();
    expect(screen.getByText("regression-1.spec.ts")).toBeInTheDocument();
    const code = screen.getByText(/@playwright\/test/, { selector: "code" });
    expect(code.textContent).toBe(suite.tests[0]!.playwright_source);
  });

  it("keeps the recorded device when only one viewport dimension is known", () => {
    const test = makeGeneratedTest({ device: "mobile", viewport: { width: 390 } });
    render(<RegressionPanel suite={makeSuite({ tests: [test] })} />);
    expect(screen.getByText("mobile")).toBeInTheDocument();
    expect(screen.queryByText(/390 ×/)).toBeNull();
  });

  it("shows an empty state when the generator produced nothing", () => {
    render(<RegressionPanel suite={makeSuite({ tests: [], generated: 0, unsupported: 0 })} />);

    expect(screen.getByText("No regression tests for this run")).toBeInTheDocument();
    expect(screen.getByText(/MIRROR does not invent selectors or steps/i)).toBeInTheDocument();
  });
});

describe("ReplaySummary", () => {
  it("counts only the outcomes the backend actually reported", () => {
    render(<ReplaySummary replay={makeReplay()} />);

    expect(screen.getByText("1 tests replayed")).toBeInTheDocument();
    expect(screen.getByText("1 reproduced the bug")).toBeInTheDocument();
    expect(screen.getByText("1 passed on the corrected fixture")).toBeInTheDocument();
  });
});
