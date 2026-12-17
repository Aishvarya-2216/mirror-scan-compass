const offline = async () => ({
  ok: false as const,
  error: { kind: "offline" as const, status: 0, message: "Static public demo mode." },
});

export const fetchHealth = offline;
export const fetchDemoFixtures = offline;
export const fetchScannerConfig = offline;
export const startDemoScan = offline;
export const startDemoPersona = offline;
export const startDemoRegression = offline;
export const replayDemoSuite = offline;
export const startLiveScan = offline;
export const startLiveCrawl = offline;
export const startLiveRegression = offline;
export const startLiveSimulation = offline;
export const listSites = offline;
export const addSite = offline;
export const revokeSite = offline;
export const inspectSite = offline;
export const fetchDynamicStatus = offline;
export const listDynamicSites = offline;
export const listScanHistory = offline;
export const registerDynamicSite = offline;
export const startDynamicVerification = offline;
export const completeDynamicVerification = offline;
export const revokeDynamicSite = offline;
export const inspectDynamicSite = offline;

export const controlInspection = offline;
