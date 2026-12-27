import {
  useEffect,
  useRef,
  type ReactNode,
} from "react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

gsap.registerPlugin(ScrollTrigger);

interface ScrollRevealProps {
  children: ReactNode;
  scrollContainerRef?: React.RefObject<HTMLElement | null>;
  enableBlur?: boolean;
  baseOpacity?: number;
  baseRotation?: number;
  blurStrength?: number;
  containerClassName?: string;
  textClassName?: string;
  rotationEnd?: string;
  wordAnimationEnd?: string;
}

/**
 * Adaptation of DavidHDev/react-bits ScrollReveal.
 * Preserves inline serif emphasis (<em>) and line breaks (<br />) while
 * splitting text nodes into word spans for GSAP ScrollTrigger scrub reveals.
 */
export function ScrollReveal({
  children,
  scrollContainerRef,
  enableBlur = true,
  baseOpacity = 0.14,
  baseRotation = 2.5,
  blurStrength = 4,
  containerClassName = "",
  textClassName = "",
  rotationEnd = "bottom 75%",
  wordAnimationEnd = "bottom 65%",
}: ScrollRevealProps) {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    const scroller = scrollContainerRef?.current ?? undefined;
    const triggerBase = scroller ? { trigger: el, scroller } : { trigger: el };
    const ctx = gsap.context(() => {
      gsap.fromTo(
        el,
        { transformOrigin: "0% 50%", rotate: baseRotation },
        {
          ease: "none",
          rotate: 0,
          scrollTrigger: {
            ...triggerBase,
            start: "top 92%",
            end: rotationEnd,
            scrub: true,
          },
        },
      );

      // Animate the container as a whole instead of splitting into words.
      // Word splitting created N DOM nodes and per-word blur/opacity
      // animations that blocked the main thread and caused CLS.
      gsap.fromTo(
        el,
        { opacity: baseOpacity, filter: `blur(${blurStrength}px)` },
        {
          ease: "none",
          opacity: 1,
          filter: "blur(0px)",
          scrollTrigger: {
            ...triggerBase,
            start: "top 90%",
            end: wordAnimationEnd,
            scrub: true,
          },
        },
      );
    }, el);

    return () => ctx.revert();
  }, [
    scrollContainerRef,
    enableBlur,
    baseRotation,
    baseOpacity,
    rotationEnd,
    wordAnimationEnd,
    blurStrength,
  ]);

  return (
    <div ref={containerRef} className={`rb-scroll-reveal ${containerClassName}`}>
      <span className="sr-only">{children}</span>
      <div className={`rb-scroll-reveal-text ${textClassName}`} aria-hidden="true">{children}</div>
    </div>
  );
}
