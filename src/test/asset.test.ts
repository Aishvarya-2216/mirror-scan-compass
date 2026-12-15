import { describe, expect, it } from "vitest";

import { assetUrl } from "@/lib/asset";

describe("assetUrl", () => {
  it("stays root-absolute when the base is / (Azure SSR deployment)", () => {
    expect(import.meta.env.BASE_URL).toBe("/");
    expect(assetUrl("mirror.svg")).toBe("/mirror.svg");
    expect(assetUrl("mirror-paint.webp")).toBe("/mirror-paint.webp");
    expect(assetUrl("fonts/geist.woff2")).toBe("/fonts/geist.woff2");
  });

  it("tolerates a leading slash in the path without doubling it", () => {
    expect(assetUrl("/mirror.svg")).toBe("/mirror.svg");
    expect(assetUrl("//mirror.svg")).toBe("/mirror.svg");
  });
});
