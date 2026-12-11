import { describe, expect, it } from "vitest";

import { canPreviewDemo, isValidSiteUrl, normalizeSiteUrl } from "@/lib/scan-validation";

describe("demo scan setup", () => {
  it("normalizes bare website names and accepts HTTP or HTTPS only", () => {
    expect(normalizeSiteUrl("  example.com  ")).toBe("https://example.com");
    expect(isValidSiteUrl("https://example.com")).toBe(true);
    expect(isValidSiteUrl("http://localhost:3000")).toBe(true);
    expect(isValidSiteUrl("javascript:alert(1)")).toBe(false);
    expect(isValidSiteUrl("not a website")).toBe(false);
  });

  it("requires ownership confirmation and a valid site before opening sample results", () => {
    expect(canPreviewDemo("example.com", false)).toBe(false);
    expect(canPreviewDemo("not a website", true)).toBe(false);
    expect(canPreviewDemo("example.com", true)).toBe(true);
  });
});