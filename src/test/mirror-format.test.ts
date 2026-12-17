/**
 * Tests for the presentation helpers (`src/lib/mirror-format.ts`).
 *
 * The two rules that file states are the two rules tested here: nothing is
 * invented, and anything derived from a scanned website is treated as hostile.
 */

import { describe, expect, it } from "vitest";

import {
  SEVERITY_ORDER,
  categoryLabel,
  collectFailedRequests,
  collectJavascriptErrors,
  countFindings,
  formatDuration,
  hostLabel,
  layoutGraph,
  nodeStateDot,
  nodeStateLabel,
  pathLabel,
  pluralize,
  pngDataUrl,
  safeExternalHref,
  verificationLabel,
} from "@/lib/mirror-format";
import { makeBug, makeCrawl, makeGraph } from "./mirror-fixtures";

describe("untrusted content", () => {
  it("only lets absolute http(s) links through", () => {
    expect(safeExternalHref("https://example.com/a?b=1")).toBe("https://example.com/a?b=1");
    expect(safeExternalHref("http://example.com/")).toBe("http://example.com/");
    for (const hostile of [
      "javascript:alert(1)",
      "JavaScript:alert(1)",
      "data:text/html;base64,PHNjcmlwdD4=",
      "vbscript:msgbox(1)",
      "file:///etc/passwd",
      "/relative/path",
      "",
      "   ",
      "not a url",
    ]) {
      expect(safeExternalHref(hostile)).toBeNull();
    }
    expect(safeExternalHref(null)).toBeNull();
    expect(safeExternalHref(undefined)).toBeNull();
  });

  it("only renders a base64 payload that really looks like a PNG", () => {
    expect(pngDataUrl("iVBORw0KGgo=")).toBe("data:image/png;base64,iVBORw0KGgo=");
    expect(pngDataUrl("PHN2ZyBvbmxvYWQ9YWxlcnQoMSk+")).toBeNull();
    expect(pngDataUrl("")).toBeNull();
    expect(pngDataUrl(null)).toBeNull();
    expect(pngDataUrl(undefined)).toBeNull();
  });
});

describe("labels", () => {
  it("turns a detector category into copy, falling back to the raw value", () => {
    expect(categoryLabel("broken_link")).toBe("Broken link");
    expect(categoryLabel("mobile_overflow")).toBe("Mobile overflow");
    expect(categoryLabel("something_new")).toBe("something new");
  });

  it("keeps 'suspected' distinct from 'confirmed'", () => {
    expect(verificationLabel("confirmed")).toBe("Confirmed");
    expect(verificationLabel("suspected")).toBe("Suspected");
  });

  it("names every crawler node state", () => {
    expect(nodeStateLabel("scanned")).toBe("Scanned");
    expect(nodeStateLabel("failed")).toBe("Failed");
    expect(nodeStateLabel("blocked")).toBe("Blocked");
    expect(nodeStateLabel("limited")).toBe("Limit reached");
    expect(nodeStateDot("failed")).toBe("bg-critical");
  });
});

describe("numbers and text", () => {
  it("formats real durations and refuses to invent one", () => {
    expect(formatDuration(0)).toBe("0 ms");
    expect(formatDuration(480)).toBe("480 ms");
    expect(formatDuration(1_500)).toBe("1.5 s");
    expect(formatDuration(12_000)).toBe("12 s");
    expect(formatDuration(138_000)).toBe("2m 18s");
    expect(formatDuration(Number.NaN)).toBe("—");
    expect(formatDuration(-1)).toBe("—");
  });

  it("never throws on a malformed URL", () => {
    expect(hostLabel("https://example.com/a?b=1")).toBe("example.com");
    expect(hostLabel("not a url")).toBe("not a url");
    expect(pathLabel("https://example.com/a?b=1")).toBe("/a?b=1");
    expect(pathLabel("not a url")).toBe("not a url");
  });

  it("pluralises counts", () => {
    expect(pluralize(1, "finding")).toBe("1 finding");
    expect(pluralize(0, "finding")).toBe("0 findings");
  });
});

describe("countFindings", () => {
  it("derives every number from the findings it was given", () => {
    const findings = [
      makeBug({ fingerprint: "a", severity: "critical", verification: "confirmed", category: "broken_link" }),
      makeBug({ fingerprint: "b", severity: "high", verification: "suspected", category: "broken_link" }),
      makeBug({ fingerprint: "c", severity: "low", verification: "suspected", category: "mobile_overflow", persona: "mobile", personas: ["mobile"] }),
    ];
    const counts = countFindings(findings);
    expect(counts.total).toBe(3);
    expect(counts.confirmed).toBe(1);
    expect(counts.suspected).toBe(2);
    expect(counts.bySeverity).toEqual({ critical: 1, high: 1, medium: 0, low: 1, info: 0 });
    expect(counts.categories[0]).toEqual({ category: "broken_link", count: 2 });
    expect(counts.personas).toContain("mobile");
  });

  it("reports zeroes rather than a placeholder for an empty run", () => {
    const counts = countFindings([]);
    expect(counts.total).toBe(0);
    expect(counts.suspected).toBe(0);
    expect(counts.categories).toEqual([]);
  });
});

describe("crawl evidence", () => {
  it("de-duplicates JavaScript errors and failed requests across pages", () => {
    const crawl = makeCrawl();
    const errors = collectJavascriptErrors(crawl.pages);
    expect(errors).toHaveLength(1);
    expect(errors[0]!.url).toBe(`${crawl.start_url}products`);

    const failed = collectFailedRequests(crawl.pages);
    expect(failed).toHaveLength(1);
    expect(failed[0]!.status_code).toBe(404);
    expect(failed[0]!.page).toBe(`${crawl.start_url}products`);
  });
});

describe("layoutGraph", () => {
  it("lays the crawler's real nodes out by BFS depth", () => {
    const layout = layoutGraph(makeGraph());
    expect(layout.nodes).toHaveLength(4);
    expect(layout.columns).toBe(3);

    const root = layout.nodes.find((node) => node.depth === 0)!;
    const deepest = layout.nodes.find((node) => node.depth === 2)!;
    expect(root.x).toBeLessThan(deepest.x);
    expect(root.y).toBeGreaterThanOrEqual(0);
    expect(deepest.y).toBeLessThanOrEqual(layout.height);
  });

  it("marks an edge whose destination the crawl could not load", () => {
    const layout = layoutGraph(makeGraph());
    const broken = layout.edges.filter((edge) => edge.broken);
    expect(broken).toHaveLength(1);
    expect(broken[0]!.to).toContain("offers/summer");
    expect(layout.edges.every((edge) => edge.path.startsWith("M "))).toBe(true);
  });

  it("drops an edge whose endpoints are unknown instead of drawing a bad path", () => {
    const layout = layoutGraph({
      nodes: [{ url: "https://example.com/", depth: 0, state: "scanned", status_code: 200 }],
      edges: [
        { source: "https://example.com/", target: "https://example.com/gone" },
        { source: "https://elsewhere.example/", target: "https://example.com/" },
      ],
    });
    expect(layout.nodes).toHaveLength(1);
    expect(layout.edges).toHaveLength(0);
  });

  it("renders an empty graph as empty rather than as a placeholder shape", () => {
    const layout = layoutGraph({ nodes: [], edges: [] });
    expect(layout.nodes).toEqual([]);
    expect(layout.edges).toEqual([]);
    expect(layout.columns).toBe(0);
    expect(layout.width).toBeGreaterThan(0);
  });
});

describe("severity sorting", () => {
  it("orders severities from critical down to info", () => {
    const sorted = [...SEVERITY_ORDER];
    expect(sorted[0]).toBe("critical");
    expect(sorted[sorted.length - 1]).toBe("info");
  });
});

it("keeps nodes on the same graph level separated on dense sites", () => {
  const layout = layoutGraph({
    nodes: Array.from({ length: 15 }, (_, index) => ({
      url: `https://example.com/section-${index}`,
      depth: 1,
      state: "discovered" as const,
      status_code: null,
    })),
    edges: [],
  });
  expect(layout.nodes[0]!.y).toBeGreaterThan(30);
  expect(layout.height - layout.nodes.at(-1)!.y).toBeGreaterThan(30);
  expect(layout.nodes[1]!.y - layout.nodes[0]!.y).toBeGreaterThan(44);
});
