import { gsap } from "gsap";
import { SplitText } from "gsap/SplitText";
import { ScrollTrigger } from "gsap/ScrollTrigger";

gsap.registerPlugin(SplitText, ScrollTrigger);

// React Bits SplitText and AnimatedContent, scoped to the landing page.
// Split only stable editorial copy. Live values and controls remain intact.
export function startEditorialMotion(root: HTMLElement) {
  const media = gsap.matchMedia();
  media.add(
    "(prefers-reduced-motion: no-preference)",
    () => {
      const heading = root.querySelector("h1");
      if (!heading) return;
      const split = new SplitText(heading, {
        type: "words",
        smartWrap: true,
        reduceWhiteSpace: false,
        wordsClass: "split-word",
        onSplit(self) {
          return gsap.fromTo(
            self.words,
            { opacity: 0.42, yPercent: 19, filter: "blur(5px)" },
            {
              opacity: 1,
              yPercent: 0,
              filter: "blur(0px)",
              duration: 0.78,
              stagger: { each: 0.067, from: "start" },
              ease: "power3.out",
              clearProps: "filter,opacity,transform",
            },
          );
        },
      });
      const rows = root.querySelector(".steps");
      if (rows) {
        const targets = Array.from(rows.children);
        gsap.fromTo(
          targets,
          { y: 18, opacity: 0.48 },
          {
            y: 0,
            opacity: 1,
            duration: 0.66,
            ease: "power2.out",
            stagger: { each: 0.1, from: "start" },
            clearProps: "transform,opacity",
            scrollTrigger: { trigger: rows, start: "top 90%", once: true, fastScrollEnd: true },
          },
        );
      }
      return () => split.revert();
    },
    root,
  );
  return () => media.revert();
}
