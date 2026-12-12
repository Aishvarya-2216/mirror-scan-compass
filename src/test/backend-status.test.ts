/**
 * Tests for the two hooks that drive live scanning (`src/lib/mirror-hooks.ts`).
 *
 * `useBackendStatus` is the "backend offline" experience the specification asks
 * for, and `useScanRunner` owns loading, cancellation and stale-response
 * handling. Both are exercised against a stubbed server function, so no network
 * and no Chromium are involved.
 */

import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const fetchHealth = vi.hoisted(() => vi.fn());

// The real module pulls in `@tanstack/react-start`'s server-function runtime,
// which has no meaning in jsdom. Replacing it keeps the hooks under test and
// everything else out of the graph.
vi.mock("@/lib/mirror-api", () => ({ fetchHealth }));

import type { ApiError, ApiResult } from "@/lib/mirror-backend";
import { useBackendStatus, useScanRunner } from "@/lib/mirror-hooks";

const OFFLINE_ERROR: ApiError = { kind: "offline", status: 0, message: "The MIRROR backend is unreachable." };

beforeEach(() => {
  fetchHealth.mockReset();
});

describe("useBackendStatus", () => {
  it("starts by asking, not by claiming the scanner is up", () => {
    fetchHealth.mockReturnValue(new Promise(() => {}));
    const { result } = renderHook(() => useBackendStatus());
    expect(result.current.state).toBe("checking");
    expect(result.current.error).toBeNull();
  });

  it("reports online only when the loopback service answered", async () => {
    fetchHealth.mockResolvedValue({ ok: true, data: { status: "ok" } });
    const { result } = renderHook(() => useBackendStatus());
    await waitFor(() => expect(result.current.state).toBe("online"));
    expect(result.current.error).toBeNull();
    expect(fetchHealth).toHaveBeenCalledTimes(1);
  });

  it("reports offline with the reason the adapter gave", async () => {
    fetchHealth.mockResolvedValue({ ok: false, error: OFFLINE_ERROR });
    const { result } = renderHook(() => useBackendStatus());
    await waitFor(() => expect(result.current.state).toBe("offline"));
    expect(result.current.error).toEqual(OFFLINE_ERROR);
  });

  it("reports offline when the call itself throws", async () => {
    fetchHealth.mockRejectedValue(new Error("server function unavailable"));
    const { result } = renderHook(() => useBackendStatus());
    await waitFor(() => expect(result.current.state).toBe("offline"));
    expect(result.current.error?.message).toBe("server function unavailable");
  });

  it("re-checks on demand rather than caching the first answer", async () => {
    fetchHealth.mockResolvedValueOnce({ ok: false, error: OFFLINE_ERROR });
    const { result } = renderHook(() => useBackendStatus());
    await waitFor(() => expect(result.current.state).toBe("offline"));

    fetchHealth.mockResolvedValueOnce({ ok: true, data: { status: "ok" } });
    act(() => result.current.refresh());
    await waitFor(() => expect(result.current.state).toBe("online"));
    expect(fetchHealth).toHaveBeenCalledTimes(2);
  });
});

function deferred() {
  let resolve!: (value: ApiResult<string>) => void;
  const promise = new Promise<ApiResult<string>>((resolver) => {
    resolve = resolver;
  });
  return { promise, resolve };
}

describe("useScanRunner", () => {
  it("is idle until a scan starts, and reports the phase while it runs", async () => {
    const { result } = renderHook(() => useScanRunner());
    expect(result.current.busy).toBe(false);
    expect(result.current.phase).toBeNull();
    expect(result.current.startedAt).toBe(0);

    const work = deferred();
    let pending!: Promise<string | null>;
    await act(async () => {
      pending = result.current.run(() => work.promise);
    });

    expect(result.current.busy).toBe(true);
    expect(result.current.phase).toBe("preparing");
    expect(result.current.startedAt).toBeGreaterThan(0);

    await act(async () => {
      work.resolve({ ok: true, data: "result" });
      await pending;
    });

    expect(result.current.busy).toBe(false);
    expect(result.current.phase).toBeNull();
  });

  it("returns the backend's data on success and surfaces a failure unchanged", async () => {
    const { result } = renderHook(() => useScanRunner());

    let ok!: string | null;
    await act(async () => {
      ok = await result.current.run(async () => ({ ok: true, data: "payload" }));
    });
    expect(ok).toBe("payload");
    expect(result.current.error).toBeNull();

    let failed!: string | null;
    await act(async () => {
      failed = await result.current.run<string>(async () => ({ ok: false, error: OFFLINE_ERROR }));
    });
    expect(failed).toBeNull();
    expect(result.current.error).toEqual(OFFLINE_ERROR);
  });

  it("treats a cancellation as a cancellation, not as a failed scan", async () => {
    const { result } = renderHook(() => useScanRunner());
    const work = deferred();
    let pending!: Promise<string | null>;
    await act(async () => {
      pending = result.current.run(() => work.promise);
    });

    await act(async () => {
      result.current.cancel();
    });

    expect(result.current.cancelled).toBe(true);
    expect(result.current.busy).toBe(false);
    expect(result.current.error).toBeNull();

    await act(async () => {
      work.resolve({ ok: true, data: "late" });
      await pending;
    });
    expect(await pending).toBeNull();
  });

  it("ignores a superseded run instead of letting it overwrite newer state", async () => {
    const { result } = renderHook(() => useScanRunner());
    const first = deferred();
    const second = deferred();

    let firstRun!: Promise<string | null>;
    let secondRun!: Promise<string | null>;
    await act(async () => {
      firstRun = result.current.run(() => first.promise);
      secondRun = result.current.run(() => second.promise);
    });

    await act(async () => {
      first.resolve({ ok: true, data: "stale" });
      await firstRun;
    });
    expect(await firstRun).toBeNull();

    await act(async () => {
      second.resolve({ ok: true, data: "fresh" });
      await secondRun;
    });
    expect(await secondRun).toBe("fresh");
  });

  it("clears every piece of state on reset", async () => {
    const { result } = renderHook(() => useScanRunner());
    await act(async () => {
      await result.current.run(async () => ({ ok: false, error: OFFLINE_ERROR }));
    });
    expect(result.current.error).not.toBeNull();

    act(() => result.current.reset());
    expect(result.current.error).toBeNull();
    expect(result.current.cancelled).toBe(false);
    expect(result.current.phase).toBeNull();
    expect(result.current.busy).toBe(false);
  });
});
