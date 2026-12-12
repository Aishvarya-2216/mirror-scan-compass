export function normalizeSiteUrl(value: string) {
  const trimmed = value.trim();
  if (!trimmed || /^https?:\/\//i.test(trimmed)) return trimmed;
  return `https://${trimmed}`;
}

export function isValidSiteUrl(value: string) {
  try {
    const parsed = new URL(value);
    return (parsed.protocol === "http:" || parsed.protocol === "https:") &&
      !parsed.username && !parsed.password && parsed.hostname.length > 0;
  } catch {
    return false;
  }
}

export function canPreviewDemo(url: string, permissionConfirmed: boolean) {
  return permissionConfirmed && isValidSiteUrl(normalizeSiteUrl(url));
}

export function displaySiteHost(value?: string) {
  if (!value) return "shop.mirror-demo.dev";
  try {
    return new URL(normalizeSiteUrl(value)).hostname;
  } catch {
    return value;
  }
}
// Transfer the landing page draft without writing a target URL to browser
// history, Vite request logs, localStorage or the page's referrer.
let pendingDraft: string | undefined;

export function rememberDraft(value: string) {
  pendingDraft = value;
}

export function takeDraft() {
  const value = pendingDraft;
  pendingDraft = undefined;
  return value;
}
