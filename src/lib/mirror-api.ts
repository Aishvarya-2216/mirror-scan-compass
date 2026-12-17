/**
 * The UI's only door to the scanner.
 *
 * Every export here is a TanStack Start server function: the client gets a
 * generated fetch stub, the handler (and therefore `mirror-backend.ts`, the
 * fixed backend origin, and the approved-target list) stays on the server.
 *
 * The handlers never throw for an expected failure. They return the
 * `ApiResult` union from `mirror-backend.ts`, so a component can always render
 * the difference between "the backend is offline", "the target is not
 * approved", "the scanner is busy" and "the request was cancelled".
 */

import { createServerFn } from "@tanstack/react-start";
import { getRequest } from "@tanstack/react-start/server";

import * as backend from "./mirror-backend";

/** `GET /health` — backend reachability, used by the workspace status chip. */
export const fetchHealth = createServerFn({ method: "GET", strict: false }).handler(async () =>
  backend.health(),
);

/** `GET /api/v1/demo/fixtures` — the reviewed cases the demo supports. */
export const fetchDemoFixtures = createServerFn({ method: "GET", strict: false }).handler(async () =>
  backend.demoFixtures(),
);

/**
 * Local scanner configuration: whether a live scan is possible at all, which
 * targets the operator approved, and the backend's own limits. No request is
 * made to the backend and no backend address is returned.
 */
export const fetchScannerConfig = createServerFn({ method: "GET", strict: false }).handler(async () =>
  backend.scannerConfig(),
);

/**
 * `POST /api/v1/demo/scan` — crawl one reviewed fixture tree at the device its
 * case declares. The caller chooses only which reviewed tree, which reviewed
 * path, and how far; there is no host to supply.
 */
export const startDemoScan = createServerFn({ method: "POST", strict: false })
  .validator(backend.demoRunRequestSchema)
  .handler(async ({ data }) => backend.demoScan(data, { signal: getRequest().signal }));

/** One controlled, digest-checked trail library journey. */
export const startDemoPersona = createServerFn({ method: "POST", strict: false })
  .validator(backend.demoPersonaSchema)
  .handler(async ({ data }) => backend.demoPersona(data, { signal: getRequest().signal }));

/** `POST /api/v1/demo/regression` — generate tests from a reviewed bug. */
export const startDemoRegression = createServerFn({ method: "POST", strict: false })
  .validator(backend.demoRunRequestSchema)
  .handler(async ({ data }) => backend.demoRegression(data, { signal: getRequest().signal }));

/**
 * `POST /api/v1/demo/replay` — replay every generated test against the buggy
 * and the corrected tree. This is the only place MIRROR reports a test as
 * executed, and the outcome always comes from the backend.
 */
export const replayDemoSuite = createServerFn({ method: "POST", strict: false })
  .validator(backend.demoRunRequestSchema)
  .handler(async ({ data }) => backend.demoReplay(data, { signal: getRequest().signal }));

/** `POST /api/v1/scan` — a single approved page, one screenshot. */
export const startLiveScan = createServerFn({ method: "POST", strict: false })
  .validator(backend.liveScanRequestSchema)
  .handler(async ({ data }) => backend.liveScan(data, { signal: getRequest().signal }));

/** `POST /api/v1/crawl` — bounded traversal of an approved origin. */
export const startLiveCrawl = createServerFn({ method: "POST", strict: false })
  .validator(backend.liveCrawlRequestSchema)
  .handler(async ({ data }) => backend.liveCrawl(data, { signal: getRequest().signal }));

/** `POST /api/v1/regression` — crawl an approved origin, then generate tests. */
export const startLiveRegression = createServerFn({ method: "POST", strict: false })
  .validator(backend.liveCrawlRequestSchema)
  .handler(async ({ data }) => backend.liveRegression(data, { signal: getRequest().signal }));

/** `POST /api/v1/simulate` — drive one persona over an approved origin. */
export const startLiveSimulation = createServerFn({ method: "POST", strict: false })
  .validator(backend.liveSimulateRequestSchema)
  .handler(async ({ data }) => backend.liveSimulate(data, { signal: getRequest().signal }));

export const listSites = createServerFn({ method: "GET", strict: false })
  .handler(async () => backend.listSites({ signal: getRequest().signal }));

export const addSite = createServerFn({ method: "POST", strict: false })
  .validator(backend.addSiteSchema)
  .handler(async ({ data }) => backend.addSite(data, { signal: getRequest().signal }));

export const revokeSite = createServerFn({ method: "POST", strict: false })
  .validator(backend.siteKeySchema)
  .handler(async ({ data }) => backend.revokeSite(data, { signal: getRequest().signal }));

export const inspectSite = createServerFn({ method: "POST", strict: false })
  .validator(backend.inspectionRequestSchema)
  .handler(async ({ data }) => backend.inspectSite(data, { signal: getRequest().signal }));


export const fetchDynamicStatus = createServerFn({ method: "GET", strict: false })
  .handler(async () => backend.fetchDynamicStatus({ signal: getRequest().signal }));

export const listDynamicSites = createServerFn({ method: "GET", strict: false })
  .handler(async () => backend.listDynamicSites({ signal: getRequest().signal }));

export const listScanHistory = createServerFn({ method: "GET", strict: false })
  .handler(async () => backend.listScanHistory({ signal: getRequest().signal }));

export const registerDynamicSite = createServerFn({ method: "POST", strict: false })
  .validator(backend.dynamicRegisterSchema)
  .handler(async ({ data }) => backend.registerDynamicSite(data, { signal: getRequest().signal }));

export const startDynamicVerification = createServerFn({ method: "POST", strict: false })
  .validator(backend.dynamicVerifyStartSchema)
  .handler(async ({ data }) => backend.startDynamicVerification(data, { signal: getRequest().signal }));

export const completeDynamicVerification = createServerFn({ method: "POST", strict: false })
  .validator(backend.siteKeySchema)
  .handler(async ({ data }) => backend.completeDynamicVerification(data, { signal: getRequest().signal }));

export const revokeDynamicSite = createServerFn({ method: "POST", strict: false })
  .validator(backend.siteKeySchema)
  .handler(async ({ data }) => backend.revokeDynamicSite(data, { signal: getRequest().signal }));

export const inspectDynamicSite = createServerFn({ method: "POST", strict: false })
  .validator(backend.dynamicInspectionRequestSchema)
  .handler(async ({ data }) => backend.inspectDynamicSite(data, { signal: getRequest().signal }));

export const controlInspection = createServerFn({ method: "POST", strict: false })
  .validator(backend.inspectionControlSchema)
  .handler(async ({ data }) => backend.controlInspection(data, { signal: getRequest().signal }));
