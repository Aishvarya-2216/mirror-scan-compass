/**
 * Tests for the server-side adapter (`src/lib/mirror-backend.ts`).
 *
 * Three things are asserted here, and they are the three things the Phase 6
 * security model actually depends on:
 *
 *  1. **The destination is fixed.** Only a loopback origin resolves, and a live
 *     scan needs a target the operator explicitly approved.
 *  2. **No client header is ever forwarded.** The request is rebuilt from
 *     nothing, so a browser cannot spoof `Origin`/`Host` and cannot make the
 *     FastAPI service think the call came from a browser.
 *  3. **Failures keep their meaning.** Offline, timeout, cancellation, policy
 *     rejection and contract drift are distinguishable, because the UI explains
 *     each one differently.
 *
 * The adapter takes a `fetchImpl` seam, so these run against a fake transport
 * with no network and no Chromium.
 */

import { afterEach, describe, expect, it, vi } from "vitest";

import { MAX_PAGES, MAX_URL_LENGTH } from "@/lib/mirror-contracts";
import {
  DEFAULT_BACKEND_ORIGIN,
  OperationRegistry,
  allowedTargetOrigins,
  demoScan,
  health,
  linkedSignal,
  liveCrawl,
  liveScan,
  normalizeOrigin,
  resolveBackendOrigin,
  scannerConfig,
  targetDecision,
} from "@/lib/mirror-backend";

const LOOPBACK = "http://127.0.0.1:8000";

interface RecordedCall {
  url: string;
  init: RequestInit;
}

function fakeResponse(body: unknown, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response;
}

function brokenJsonResponse(status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => {
      throw new SyntaxError("Unexpected token < in JSON");
    },
  } as unknown as Response;
}

function transport(handler: () => Response) {
  const calls: RecordedCall[] = [];
  const impl = (async (input: unknown, init?: RequestInit) => {
    calls.push({ url: String(input), init: init ?? {} });
    return handler();
  }) as unknown as typeof fetch;
  return { impl, calls };
}

function headersOf(call: RecordedCall): Record<string, string> {
  return (call.init.headers ?? {}) as Record<string, string>;
}

afterEach(() => {
  vi.useRealTimers();
});

describe("normalizeOrigin", () => {
  it("accepts a bare http(s) origin and strips a trailing slash", () => {
    expect(normalizeOrigin("http://127.0.0.1:8000")).toBe("http://127.0.0.1:8000");
    expect(normalizeOrigin("  http://127.0.0.1:8000/  ")).toBe("http://127.0.0.1:8000");
    expect(normalizeOrigin("https://mirror.example.com")).toBe("https://mirror.example.com");
  });

  it("fails closed on anything that is not a plain origin", () => {
    expect(normalizeOrigin(undefined)).toBeNull();
    expect(normalizeOrigin(null)).toBeNull();
    expect(normalizeOrigin("")).toBeNull();
    expect(normalizeOrigin("   ")).toBeNull();
    expect(normalizeOrigin("127.0.0.1:8000")).toBeNull();
    expect(normalizeOrigin("file:///etc/passwd")).toBeNull();
    expect(normalizeOrigin("ftp://127.0.0.1")).toBeNull();
    expect(normalizeOrigin("http://user:secret@127.0.0.1:8000")).toBeNull();
    expect(normalizeOrigin("http://127.0.0.1:8000/?a=1")).toBeNull();
    expect(normalizeOrigin("http://127.0.0.1:8000/#frag")).toBeNull();
    expect(normalizeOrigin("http://127.0.0.1:8000/health")).toBeNull();
  });
});

describe("resolveBackendOrigin", () => {
  it("falls back to the documented loopback default", () => {
    expect(resolveBackendOrigin(undefined)).toBe(DEFAULT_BACKEND_ORIGIN);
    expect(resolveBackendOrigin("")).toBe(DEFAULT_BACKEND_ORIGIN);
    expect(DEFAULT_BACKEND_ORIGIN).toBe(LOOPBACK);
  });

  it("refuses any destination that is not loopback", () => {
    expect(resolveBackendOrigin("http://0.0.0.0:8000")).toBeNull();
    expect(resolveBackendOrigin("http://192.168.1.20:8000")).toBeNull();
    expect(resolveBackendOrigin("https://backend.example.com")).toBeNull();
    expect(resolveBackendOrigin("http://metadata.google.internal")).toBeNull();
    expect(resolveBackendOrigin("not a url")).toBeNull();
  });

  it("accepts loopback spelled the three ways the backend accepts", () => {
    expect(resolveBackendOrigin("http://localhost:9000")).toBe("http://localhost:9000");
    expect(resolveBackendOrigin("http://[::1]:8000")).toBe("http://[::1]:8000");
    expect(resolveBackendOrigin("http://127.0.0.1")).toBe("http://127.0.0.1");
  });
});

describe("allowedTargetOrigins", () => {
  it("is empty unless the operator configured an approved target", () => {
    expect(allowedTargetOrigins(undefined)).toEqual([]);
    expect(allowedTargetOrigins("")).toEqual([]);
    expect(allowedTargetOrigins("   ")).toEqual([]);
  });

  it("normalises, de-duplicates and drops unusable entries", () => {
    expect(allowedTargetOrigins("https://a.example, http://b.example/ , https://a.example, nope")).toEqual([
      "https://a.example",
      "http://b.example",
    ]);
  });
});

describe("targetDecision", () => {
  const approved = ["https://approved.example"];

  it("allows an exact approved origin and reports it", () => {
    const decision = targetDecision("https://approved.example/pricing?plan=pro", approved);
    expect(decision.allowed).toBe(true);
    expect(decision.origin).toBe("https://approved.example");
  });

  it("rejects a different host, a subdomain and another scheme", () => {
    for (const candidate of [
      "https://approved.example.evil.test/",
      "https://evil.test/",
      "http://approved.example/",
    ]) {
      expect(targetDecision(candidate, approved).allowed).toBe(false);
    }
  });

  it("rejects everything when no target is approved", () => {
    const decision = targetDecision("https://approved.example/", []);
    expect(decision.allowed).toBe(false);
    expect(decision.reason).toContain("no approved live target");
  });

  it("rejects a non-http scheme, an unparsable value and an over-long URL", () => {
    expect(targetDecision("javascript:alert(1)", approved).allowed).toBe(false);
    expect(targetDecision("file:///etc/hosts", approved).allowed).toBe(false);
    expect(targetDecision("not a url", approved).allowed).toBe(false);
    expect(targetDecision(`https://approved.example/${"a".repeat(MAX_URL_LENGTH)}`, approved).allowed).toBe(false);
  });
});

describe("OperationRegistry", () => {
  it("refuses a duplicate concurrent operation and allows it again after release", () => {
    const registry = new OperationRegistry();
    expect(registry.acquire("demo")).toEqual({ ok: true });
    const second = registry.acquire("demo");
    expect(second.ok).toBe(false);
    if (!second.ok) expect(second.message).toContain("already running");
    expect(registry.busy).toEqual(["demo"]);
    registry.release("demo");
    expect(registry.busy).toEqual([]);
    expect(registry.acquire("demo")).toEqual({ ok: true });
  });

  it("counts only rate-limited work against the per-minute budget", () => {
    const registry = new OperationRegistry(60_000, 2);
    expect(registry.acquire("a", { rateLimited: true, now: 0 }).ok).toBe(true);
    registry.release("a");
    expect(registry.acquire("b", { rateLimited: false, now: 0 }).ok).toBe(true);
    registry.release("b");
    expect(registry.acquire("c", { rateLimited: true, now: 1 }).ok).toBe(true);
    registry.release("c");
    const fourth = registry.acquire("d", { rateLimited: true, now: 2 });
    expect(fourth.ok).toBe(false);
    if (!fourth.ok) expect(fourth.message).toContain("limit reached");
  });

  it("forgets rate-limit entries once the window has passed", () => {
    const registry = new OperationRegistry(1_000, 1);
    expect(registry.acquire("a", { rateLimited: true, now: 0 }).ok).toBe(true);
    registry.release("a");
    expect(registry.acquire("b", { rateLimited: true, now: 5_000 }).ok).toBe(true);
  });
});

describe("linkedSignal", () => {
  it("aborts on its own deadline and reports that it timed out", () => {
    vi.useFakeTimers();
    const linked = linkedSignal(undefined, 50);
    expect(linked.signal.aborted).toBe(false);
    vi.advanceTimersByTime(51);
    expect(linked.signal.aborted).toBe(true);
    expect(linked.timedOut()).toBe(true);
    linked.cleanup();
  });

  it("forwards a caller abort without claiming a timeout", () => {
    const caller = new AbortController();
    const linked = linkedSignal(caller.signal, 10_000);
    caller.abort();
    expect(linked.signal.aborted).toBe(true);
    expect(linked.timedOut()).toBe(false);
    linked.cleanup();
  });

  it("is already aborted when the caller was, and stops listening after cleanup", () => {
    const caller = new AbortController();
    caller.abort();
    const linked = linkedSignal(caller.signal, 10_000);
    expect(linked.signal.aborted).toBe(true);
    expect(linked.timedOut()).toBe(false);
    linked.cleanup();
  });

  it("does not fire its deadline after cleanup", () => {
    vi.useFakeTimers();
    const linked = linkedSignal(undefined, 50);
    linked.cleanup();
    vi.advanceTimersByTime(5_000);
    expect(linked.signal.aborted).toBe(false);
  });
});

describe("scannerConfig", () => {
  it("reports a local computation with no network access", () => {
    const result = scannerConfig({ origin: null, allowedOrigins: [] });
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.data.backendConfigured).toBe(false);
    expect(result.data.liveEnabled).toBe(false);
    expect(result.data.limits).toEqual({ maxDepth: 4, maxPages: MAX_PAGES, maxUrlLength: MAX_URL_LENGTH });
  });

  it("enables live testing only when an origin *and* an approved target exist", () => {
    const noTarget = scannerConfig({ origin: LOOPBACK, allowedOrigins: [] });
    const withTarget = scannerConfig({ origin: LOOPBACK, allowedOrigins: ["https://approved.example"] });
    expect(noTarget.ok && noTarget.data.liveEnabled).toBe(false);
    expect(withTarget.ok && withTarget.data.liveEnabled).toBe(true);
    expect(withTarget.ok && withTarget.data.backendConfigured).toBe(true);
  });

  it("never exposes the backend's own origin to the caller", () => {
    const result = scannerConfig({ origin: LOOPBACK, allowedOrigins: ["https://approved.example"] });
    expect(JSON.stringify(result)).not.toContain("127.0.0.1");
  });
});

describe("request plumbing", () => {
  it("refuses to send anything when the origin is not configured", async () => {
    const { impl, calls } = transport(() => fakeResponse({ status: "ok" }));
    const result = await health({ origin: null, fetchImpl: impl });
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.error.kind).toBe("rejected");
    expect(calls).toHaveLength(0);
  });

  it("builds the request from nothing: no Origin, Host, Referer or client headers", async () => {
    const { impl, calls } = transport(() => fakeResponse({ status: "ok" }));
    const result = await health({ origin: LOOPBACK, fetchImpl: impl });
    expect(result.ok).toBe(true);
    expect(calls).toHaveLength(1);
    const call = calls[0]!;
    expect(call.url).toBe(`${LOOPBACK}/health`);
    expect(call.init.method).toBe("GET");
    expect(call.init.body).toBeUndefined();
    // Never follow a redirect away from the fixed destination.
    expect(call.init.redirect).toBe("error");
    const headers = headersOf(call);
    expect(headers).toEqual({ accept: "application/json" });
    for (const forbidden of ["origin", "host", "referer", "cookie", "authorization", "x-forwarded-for"]) {
      expect(Object.keys(headers)).not.toContain(forbidden);
    }
  });

  it("sends a JSON content type only on POST", async () => {
    const { impl, calls } = transport(() => fakeResponse({ status: "ok" }));
    await health({ origin: LOOPBACK, fetchImpl: impl });
    expect(headersOf(calls[0]!)).toEqual({ accept: "application/json" });
  });

  it("rejects a body larger than the backend's cap before sending it", async () => {
    const { impl, calls } = transport(() => fakeResponse({ status: "ok" }));
    const result = await demoScan(
      { fixture: "buggy", path: `/${"a".repeat(5_000)}`, max_depth: 1, max_pages: 5, include_screenshot: false },
      { origin: LOOPBACK, fetchImpl: impl },
    );
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.error.kind).toBe("invalid");
      expect(result.error.status).toBe(413);
      expect(result.error.message).toContain("larger than the scanner accepts");
    }
    expect(calls).toHaveLength(0);
  });

  it("posts a reviewed demonstration request to the demonstration endpoint", async () => {
    const { impl, calls } = transport(() =>
      fakeResponse({
        fixture: "buggy",
        crawl: {
          start_url: "http://127.0.0.1:9/",
          graph: { nodes: [], edges: [] },
          pages: [],
          findings: [],
          limits_reached: [],
          requests_used: 1,
          response_bytes: 10,
          bugs: [],
        },
        screenshot_base64: "",
        duration_ms: 250,
      }),
    );
    const result = await demoScan(
      { fixture: "buggy", path: "/index.html", max_depth: 1, max_pages: 5, include_screenshot: false },
      { origin: LOOPBACK, fetchImpl: impl },
    );
    expect(result.ok).toBe(true);
    if (result.ok) expect(result.data.fixture).toBe("buggy");
    expect(calls).toHaveLength(1);
    expect(calls[0]!.url).toBe(`${LOOPBACK}/api/v1/demo/scan`);
    expect(calls[0]!.init.method).toBe("POST");
    expect(headersOf(calls[0]!)).toEqual({ accept: "application/json", "content-type": "application/json" });
    expect(JSON.parse(String(calls[0]!.init.body))).toEqual({
      fixture: "buggy",
      path: "/index.html",
      max_depth: 1,
      max_pages: 5,
      include_screenshot: false,
    });
  });

  it("validates the response against the contract instead of trusting it", async () => {
    const wrongShape = transport(() => fakeResponse({ status: "maybe" }));
    const bad = await health({ origin: LOOPBACK, fetchImpl: wrongShape.impl });
    expect(bad.ok).toBe(false);
    if (!bad.ok) {
      expect(bad.error.kind).toBe("invalid");
      expect(bad.error.message).toBe("The scanner returned an unexpected response shape.");
    }

    // An additive backend change is fine: unknown keys are dropped, not fatal.
    const additive = transport(() => fakeResponse({ status: "ok", build: "abc123" }));
    const fine = await health({ origin: LOOPBACK, fetchImpl: additive.impl });
    expect(fine.ok).toBe(true);
    if (fine.ok) expect(fine.data).toEqual({ status: "ok" });
  });

  it("reports unreadable JSON as a contract failure, not as a crash", async () => {
    const { impl } = transport(() => brokenJsonResponse());
    const result = await health({ origin: LOOPBACK, fetchImpl: impl });
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.error.message).toContain("could not read");
  });

  it("maps HTTP failures onto specific failure kinds", async () => {
    const cases: { status: number; kind: string }[] = [
      { status: 400, kind: "invalid" },
      { status: 403, kind: "rejected" },
      { status: 429, kind: "busy" },
      { status: 500, kind: "error" },
      { status: 504, kind: "timeout" },
    ];
    for (const entry of cases) {
      const { impl } = transport(() => fakeResponse({ detail: "backend said no" }, entry.status));
      const result = await health({ origin: LOOPBACK, fetchImpl: impl });
      expect(result.ok).toBe(false);
      if (!result.ok) {
        expect(result.error.kind).toBe(entry.kind);
        // The backend's own message is surfaced when it sent one.
        expect(result.error.message).toBe("backend said no");
      }
    }
  });

  it("falls back to a status-based message when the error body is not JSON", async () => {
    const { impl } = transport(() => brokenJsonResponse(500));
    const result = await health({ origin: LOOPBACK, fetchImpl: impl });
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.error.message).toContain("HTTP 500");
  });

  it("reports a refused connection as offline, with the address to start", async () => {
    const impl = (async () => {
      throw new TypeError("fetch failed");
    }) as unknown as typeof fetch;
    const result = await health({ origin: LOOPBACK, fetchImpl: impl });
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.error.kind).toBe("offline");
      expect(result.error.status).toBe(0);
      expect(result.error.message).toContain("127.0.0.1:8000");
    }
  });

  it("reports a caller cancellation as cancelled rather than as a failure", async () => {
    const controller = new AbortController();
    const impl = (async () => {
      controller.abort();
      throw new DOMException("Aborted", "AbortError");
    }) as unknown as typeof fetch;
    const result = await health({ origin: LOOPBACK, fetchImpl: impl, signal: controller.signal });
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.error.kind).toBe("cancelled");
  });
});

describe("live scanning security boundary", () => {
  it("refuses an unapproved origin before any request leaves the server", async () => {
    const { impl, calls } = transport(() => fakeResponse({ status: "ok" }));
    const result = await liveScan(
      { url: "https://not-approved.example/", permission_confirmed: true },
      { origin: LOOPBACK, allowedOrigins: ["https://approved.example"], fetchImpl: impl },
    );
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.error.kind).toBe("rejected");
      expect(result.error.status).toBe(403);
    }
    expect(calls).toHaveLength(0);
  });

  it("refuses every live operation when nothing is approved", async () => {
    const { impl, calls } = transport(() => fakeResponse({ status: "ok" }));
    const options = { origin: LOOPBACK, allowedOrigins: [] as string[], fetchImpl: impl };
    const results = await Promise.all([
      liveScan({ url: "https://anything.example/", permission_confirmed: true }, options),
      liveCrawl({ url: "https://anything.example/", permission_confirmed: true, max_depth: 1, max_pages: 5 }, options),
    ]);
    expect(results.every((entry) => !entry.ok)).toBe(true);
    expect(calls).toHaveLength(0);
  });

  it("only targets the configured origin, never the requested URL's host", async () => {
    const { impl, calls } = transport(() =>
      fakeResponse({
        url: "https://approved.example/",
        title: "Approved",
        status_code: 200,
        internal_links: [],
        javascript_errors: [],
        failed_requests: [],
        load_duration_ms: 42,
        screenshot_base64: "",
      }),
    );
    const result = await liveScan(
      { url: "https://approved.example/pricing", permission_confirmed: true },
      { origin: LOOPBACK, allowedOrigins: ["https://approved.example"], fetchImpl: impl },
    );
    expect(result.ok).toBe(true);
    expect(calls).toHaveLength(1);
    expect(calls[0]!.url).toBe(`${LOOPBACK}/api/v1/scan`);
    expect(headersOf(calls[0]!)).toEqual({ accept: "application/json", "content-type": "application/json" });
  });
});

describe("report safety", () => {
  it("rejects user info even for an approved host", () => {
    expect(targetDecision("https://user:secret@example.test/", ["https://example.test"]).allowed).toBe(false);
  });

  it("keeps cancellation connected while reading a response body", async () => {
    const caller = new AbortController();
    const result = await health({
      signal: caller.signal,
      fetchImpl: async (_url, init) => ({
        status: 200, ok: true,
        json: async () => {
          caller.abort();
          init?.signal?.throwIfAborted();
          return { status: "ok" };
        },
      }) as Response,
    });
    expect(result).toMatchObject({ ok: false, error: { kind: "cancelled" } });
  });

  it("rejects oversized streams without parsing page contents", async () => {
    const cancel = vi.fn();
    const reader = { read: async () => ({ done: false, value: new Uint8Array(16 * 1024 * 1024 + 1) }), cancel, releaseLock: vi.fn() };
    const fetchImpl = async () => ({ ok: true, status: 200, body: { getReader: () => reader } }) as unknown as Response;
    expect(await health({ fetchImpl })).toMatchObject({ ok: false, error: { kind: "invalid" } });
    expect(cancel).toHaveBeenCalledOnce();
    expect(reader.releaseLock).toHaveBeenCalledOnce();
  });
});
