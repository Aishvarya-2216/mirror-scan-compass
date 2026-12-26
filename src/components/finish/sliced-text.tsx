import { useEffect, useRef } from "react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

gsap.registerPlugin(ScrollTrigger);

interface SlicedTextProps {
  text: string;
  slices?: number;
  className?: string;
}

/**
 * Adaptation of codrops/SlicedTextEffect.
 * Duplicates the display string across clipped horizontal slices and animates
 * their lateral/vertical convergence on scroll with controlled metallic lighting.
 */
export function SlicedText({ text, slices = 5, className = "" }: SlicedTextProps) {
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    const layerEls = root.querySelectorAll<HTMLElement>(".sliced-layer");
    const sheenEl = root.querySelector<HTMLElement>(".sliced-sheen");
    if (layerEls.length === 0) return;

    const ctx = gsap.context(() => {
      layerEls.forEach((layer, index) => {
        const center = (slices - 1) / 2;
        const offsetIndex = index - center;
        const startX = offsetIndex * 28;
        const startY = offsetIndex * -10;
        gsap.fromTo(
          layer,
          { x: startX, y: startY, opacity: 0.28 },
          {
            x: 0,
            y: 0,
            opacity: 1,
            ease: "power2.out",
            scrollTrigger: {
              trigger: root,
              start: "top 86%",
              end: "center 48%",
              scrub: 0.7,
            },
          },
        );
      });

      if (sheenEl) {
        gsap.fromTo(
          sheenEl,
          { xPercent: -120, opacity: 0 },
          {
            xPercent: 140,
            opacity: 0.85,
            ease: "none",
            scrollTrigger: {
              trigger: root,
              start: "top 75%",
              end: "bottom 35%",
              scrub: 0.8,
            },
          },
        );
      }
    }, root);

    return () => ctx.revert();
  }, [slices]);

  return (
    <div ref={rootRef} className={`sliced-text ${className}`} role="img" aria-label={text}>
      <span className="sliced-base" aria-hidden="true">
        {text}
      </span>
      {Array.from({ length: slices }, (_, i) => {
        const top = (i / slices) * 100;
        const bottom = 100 - ((i + 1) / slices) * 100;
        return (
          <span
            key={i}
            className="sliced-layer"
            aria-hidden="true"
            style={{
              clipPath: `inset(${top}% 0 ${bottom}% 0)`,
            }}
          >
            {text}
          </span>
        );
      })}
      <span className="sliced-sheen" aria-hidden="true" />
    </div>
  );
}
