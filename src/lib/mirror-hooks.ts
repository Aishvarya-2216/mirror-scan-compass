/**
 * React glue for the server functions.
 *
 * Two concerns live here:
 *
 *  * `useBackendStatus` — a real reachability probe (`GET /health` through the
 *    server function). There is no simulated "connected" state: if the call
 *    fails, the workspace says the scanner is offline.
 *  * `useScanRunner` — one in-flight scan per page. It owns the abort
 *    controller, ignores stale responses when the user starts a second run, and
 *    reports cancellation as cancellation rather than as a failure.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { fetchHealth } from "./mirror-api";
import type { ApiError, ApiResult } from "./mirror-backend";
import type { ScanPhase } from "@/components/scan-progress";

export type BackendState = "checking" | "online" | "offline";

export interface BackendStatus {
  state: BackendState;
  error: ApiError | null;
  refresh: () => void;
}

export function useBackendStatus(): BackendStatus {
  const [state, setState] = useState<BackendState>("checking");
  const [error, setError] = useState<ApiError | null>(null);
  const [nonce, setNonce] = useState(0);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    setState("checking");
    void fetchHealth()
      .then((result) => {
        if (cancelled || !mounted.current) return;
        if (result.ok) {
          setState("online");
          setError(null);
        } else {
          setState("offline");
          setError(result.error);
        }
      })
      .catch((thrown: unknown) => {
        if (cancelled || !mounted.current) return;
        setState("offline");
        setError({ kind: "offline", status: 0, message: thrown instanceof Error ? thrown.message : "The scanner could not be reached." });
      });
    return () => {
      cancelled = true;
    };
  }, [nonce]);

  const refresh = useCallback(() => setNonce((value) => value + 1), []);
  return { state, error, refresh };
}

export interface ScanRunner {
  phase: ScanPhase | null;
  error: ApiError | null;
  cancelled: boolean;
  busy: boolean;
  startedAt: number;
  /**
   * Execute one server-function call. `work` receives a phase reporter and an
   * `AbortSignal` bound to the run, so a cancelled run stops waiting.
   */
  run: <T>(
    work: (progress: (phase: ScanPhase) => void, signal: AbortSignal) => Promise<ApiResult<T>>,
  ) => Promise<T | null>;
  cancel: () => void;
  reset: () => void;
}

export function useScanRunner(): ScanRunner {
  const [phase, setPhase] = useState<ScanPhase | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [cancelled, setCancelled] = useState(false);
  const [startedAt, setStartedAt] = useState(0);
  const token = useRef(0);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => () => {
    token.current += 1;
    controller.current?.abort();
  }, []);

  const reset = useCallback(() => {
    token.current += 1;
    controller.current?.abort();
    controller.current = null;
    setPhase(null);
    setError(null);
    setCancelled(false);
  }, []);

  const cancel = useCallback(() => {
    token.current += 1;
    controller.current?.abort();
    controller.current = null;
    setPhase(null);
    setCancelled(true);
  }, []);

  const run = useCallback(
    async <T,>(work: (progress: (phase: ScanPhase) => void, signal: AbortSignal) => Promise<ApiResult<T>>): Promise<T | null> => {
      token.current += 1;
      const mine = token.current;
      controller.current?.abort();
      const abort = new AbortController();
      controller.current = abort;

      setError(null);
      setCancelled(false);
      setStartedAt(Date.now());
      setPhase("preparing");

      try {
        const result = await work((next) => {
          if (token.current === mine) setPhase(next);
        }, abort.signal);

        if (token.current !== mine) return null;

        if (result.ok) {
          setPhase("validating");
          return result.data;
        }
        setError(result.error);
        return null;
      } catch (thrown) {
        if (token.current !== mine) return null;
        if (abort.signal.aborted) {
          setCancelled(true);
          return null;
        }
        setError({ kind: "error", status: 0, message: thrown instanceof Error ? thrown.message : "The scan could not be completed." });
        return null;
      } finally {
        if (token.current === mine) setPhase(null);
      }
    },
    [],
  );

  return { phase, error, cancelled, busy: phase !== null, startedAt, run, cancel, reset };
}
