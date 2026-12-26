import {
  cloneElement,
  isValidElement,
  useEffect,
  useMemo,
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
function splitChildrenToWords(node: ReactNode, keyPrefix = "w"): ReactNode {
  if (typeof node === "string") {
    return node.split(/(\s+)/).map((part, idx) => {
      if (!part) return null;
      if (/^\s+$/.test(part)) return part;
      return (
        <span className="rb-word" key={`${keyPrefix}-${idx}`} aria-hidden="true">
          {part}
        </span>
      );
    });
  }
  if (Array.isArray(node)) {
    return node.map((child, idx) => splitChildrenToWords(child, `${keyPrefix}-${idx}`));
  }
  if (isValidElement<{ children?: ReactNode }>(node)) {
    if (node.type === "br") return node;
    return cloneElement(node, { key: `${keyPrefix}-el` }, splitChildrenToWords(node.props.children, `${keyPrefix}-c`));
  }
  return node;
}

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

  const splitContent = useMemo(() => splitChildrenToWords(children), [children]);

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

      const wordElements = el.querySelectorAll<HTMLElement>(".rb-word");
      if (wordElements.length === 0) return;

      gsap.fromTo(
        wordElements,
        { opacity: baseOpacity, willChange: "opacity, filter" },
        {
          ease: "none",
          opacity: 1,
          stagger: 0.05,
          scrollTrigger: {
            ...triggerBase,
            start: "top 90%",
            end: wordAnimationEnd,
            scrub: true,
          },
        },
      );

      if (enableBlur) {
        gsap.fromTo(
          wordElements,
          { filter: `blur(${blurStrength}px)` },
          {
            ease: "none",
            filter: "blur(0px)",
            stagger: 0.05,
            scrollTrigger: {
              ...triggerBase,
              start: "top 90%",
              end: wordAnimationEnd,
              scrub: true,
            },
          },
        );
      }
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
      <div className={`rb-scroll-reveal-text ${textClassName}`} aria-hidden="true">{splitContent}</div>
    </div>
  );
}
