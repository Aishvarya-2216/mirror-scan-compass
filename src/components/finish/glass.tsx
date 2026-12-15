import { useId, type ReactNode } from "react";

import { assetUrl } from "@/lib/asset";

// LiquidGlass + GlassFilter, shader mode. The displacement field is baked
// from upstream's shader-utils once. Zero aberration needs just one pass.
// See REPOSITORY-INTEGRATION.md for the exact source and licence.
export function MirrorGlassNavbar({ children }: { children: ReactNode }) {
  const id = "liquid-glass-" + useId().replace(/[^\w-]/g, "");
  return (
    <div className="liquid-glass">
      <svg width="0" height="0" aria-hidden="true" className="absolute">
        <defs>
          <filter
            id={id}
            x="-35%"
            y="-35%"
            width="170%"
            height="170%"
            colorInterpolationFilters="sRGB"
          >
            <feImage
              x="0"
              y="0"
              width="100%"
              height="100%"
              result="DISPLACEMENT_MAP"
              href={assetUrl("navigation-glass.png")}
              preserveAspectRatio="none"
            />
            <feDisplacementMap
              in="SourceGraphic"
              in2="DISPLACEMENT_MAP"
              scale="8"
              xChannelSelector="R"
              yChannelSelector="B"
            />
          </filter>
        </defs>
      </svg>
      <span className="glass-back" style={{ filter: "url(#" + id + ")" }} aria-hidden="true" />
      {children}
    </div>
  );
}
