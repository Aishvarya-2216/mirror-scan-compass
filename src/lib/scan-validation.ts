export function normalizeSiteUrl(value: string) {
  const trimmed = value.trim();
  if (!trimmed || /^https?:\/\//i.test(trimmed)) return trimmed;
  return `https://${trimmed}`;
}

export function isValidSiteUrl(value: string) {
  try {
    const parsed = new URL(value);
    return (parsed.protocol === "http:" || parsed.protocol === "https:") && parsed.hostname.length > 0;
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