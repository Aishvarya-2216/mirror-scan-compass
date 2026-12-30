import type { RefObject } from "react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import type { RingScrollState } from "./ring";

gsap.registerPlugin(ScrollTrigger);

const CHAPTERS = [
  { code: "01 / 04", label: "01 · Discovery" },
  { code: "02 / 04", label: "02 · Journey" },
  { code: "03 / 04", label: "03 · Evidence" },
  { code: "04 / 04", label: "04 · Regression" },
] as const;

/**
 * GSAP ScrollTrigger director for MIRROR's landing page.
 * Preserves reduced-motion accessibility, mobile usability, and 60 FPS GPU transforms.
 */
export function startEditorialMotion(
  root: HTMLElement,
  ringScrollState?: RefObject<RingScrollState>,
) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
    return () => {};
  }

  // 1. Initialize smooth anchor scrolling via native scroll.
  // (Lenis removed for performance - it added a per-frame RAF loop.)
  const onAnchorClick = (event: Event) => {
    const target = event.target as HTMLElement | null;
    const anchor = target?.closest<HTMLAnchorElement>('a[href^="#"]');
    if (!anchor) return;
    const id = anchor.getAttribute("href");
    if (!id || id === "#") return;
    const dest = root.querySelector<HTMLElement>(id);
    if (!dest) return;
    event.preventDefault();
    dest.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  root.addEventListener("click", onAnchorClick);

  let editorPointerCleanup: (() => void) | undefined;

  const media = gsap.matchMedia();

  // Shared across viewports: entrance animations, progress HUD, and steps.
  media.add(
    "(prefers-reduced-motion: no-preference)",
    () => {
      // Silver scroll-progress bar + 01/04 chapter counter synchronization.
      const progressFill = root.querySelector<HTMLElement>("[data-scroll-progress]");
      const counterEl = root.querySelector<HTMLElement>("[data-chapter-counter]");
      const labelEl = root.querySelector<HTMLElement>("[data-chapter-label]");
      const mainEl = root.querySelector<HTMLElement>("main");

      const setChapter = (index: number) => {
        const item = CHAPTERS[index] ?? CHAPTERS[0];
        if (counterEl) counterEl.textContent = item.code;
        if (labelEl) labelEl.textContent = item.label;
      };

      if (progressFill && mainEl) {
        gsap.fromTo(
          progressFill,
          { scaleX: 0 },
          {
            scaleX: 1,
            ease: "none",
            scrollTrigger: {
              trigger: mainEl,
              start: "top top",
              end: "bottom bottom",
              scrub: true,
            },
          },
        );
      }

      const chapterSelectors = [
        { selector: ".hero", index: 0 },
        { selector: '[data-chapter="02"]', index: 1 },
        { selector: '[data-chapter="03"]', index: 2 },
        { selector: '[data-chapter="04"]', index: 3 },
      ];
      chapterSelectors.forEach(({ selector, index }) => {
        const el = root.querySelector<HTMLElement>(selector);
        if (!el) return;
        ScrollTrigger.create({
          trigger: el,
          start: "top 55%",
          end: "bottom 55%",
          onEnter: () => setChapter(index),
          onEnterBack: () => setChapter(index),
        });
      });

      // Chapter headings stay visible until the scroll director is active.
      root.querySelectorAll<HTMLElement>(".rb-scroll-reveal").forEach((el) => {
        gsap.fromTo(
          el,
          { transformOrigin: "0% 50%", rotate: 2.5 },
          {
            ease: "none",
            rotate: 0,
            scrollTrigger: { trigger: el, start: "top 92%", end: "bottom 75%", scrub: true },
          },
        );
        gsap.fromTo(
          el,
          { opacity: 0.14, filter: "blur(4px)" },
          {
            ease: "none",
            opacity: 1,
            filter: "blur(0px)",
            scrollTrigger: { trigger: el, start: "top 90%", end: "bottom 65%", scrub: true },
          },
        );
      });

      root.querySelectorAll<HTMLElement>(".sliced-text").forEach((slicedText) => {
      const layerEls = slicedText.querySelectorAll<HTMLElement>(".sliced-layer");
      const sheenEl = slicedText.querySelector<HTMLElement>(".sliced-sheen");
        layerEls.forEach((layer, index) => {
          const center = (layerEls.length - 1) / 2;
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
                trigger: slicedText,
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
                trigger: slicedText,
                start: "top 75%",
                end: "bottom 35%",
                scrub: 0.8,
              },
            },
          );
        }
      });

      // How-it-works steps entrance.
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

      return () => {
        editorPointerCleanup?.();
      };
    },
    root,
  );

  // Desktop cinematic sequence: hero pin, depth camera transitions, 3D stack, cursor click, 404, 3D editor.
  media.add(
    "(min-width: 921px) and (prefers-reduced-motion: no-preference)",
    () => {
      const hero = root.querySelector<HTMLElement>(".hero-sequence");
      const heroCopy = root.querySelector<HTMLElement>(".hero-copy");
      const logoStage = root.querySelector<HTMLElement>(".logo-stage");

      if (hero && heroCopy && logoStage) {
        const heroTl = gsap.timeline({
          scrollTrigger: {
            trigger: hero,
            start: "top top",
            end: "bottom bottom",
            scrub: 0.75,
            onUpdate: (self) => {
              if (ringScrollState?.current) {
                ringScrollState.current.progress = self.progress;
              }
            },
          },
        });

        heroTl
          .to(
            logoStage,
            {
              scale: 1.08,
              yPercent: -53,
              rotationY: -10,
              duration: 0.55,
              ease: "power1.inOut",
            },
            0,
          )
          .to(
            heroCopy,
            {
              y: -26,
              duration: 0.55,
              ease: "power1.inOut",
            },
            0,
          )
          .to(
            logoStage,
            {
              scale: 0.78,
              opacity: 0.18,
              yPercent: -58,
              duration: 0.45,
              ease: "power2.in",
            },
            0.55,
          )
          .to(
            heroCopy,
            {
              y: -64,
              scale: 0.94,
              opacity: 0.12,
              duration: 0.45,
              ease: "power2.in",
            },
            0.55,
          );
      }

      // Chapter 02: Depth-based camera arrival + codrops/3DStackMotion + cursor click.
      const stackStage = root.querySelector<HTMLElement>("[data-stack-stage]");
      const stack = root.querySelector<HTMLElement>("[data-browser-stack]");
      const layer2 = root.querySelector<HTMLElement>('[data-stack-layer="2"]');
      const layer1 = root.querySelector<HTMLElement>('[data-stack-layer="1"]');
      const layer0 = root.querySelector<HTMLElement>('[data-stack-layer="0"]');
      const cursor = root.querySelector<HTMLElement>("[data-sim-cursor]");
      const ripple = root.querySelector<HTMLElement>("[data-cursor-ripple]");
      const summerLink = root.querySelector<HTMLElement>("[data-summer-link]");
      const urlTarget = root.querySelector<HTMLElement>("[data-url-target]");

      if (stackStage && stack && layer0) {
        gsap.fromTo(
          stack,
          { z: -220, rotationX: 12, scale: 0.88, opacity: 0.35 },
          {
            z: 0,
            rotationX: 0,
            scale: 1,
            opacity: 1,
            ease: "power2.out",
            scrollTrigger: {
              trigger: stackStage,
              start: "top 88%",
              end: "top 28%",
              scrub: 0.75,
            },
          },
        );

        const stackTl = gsap.timeline({
          scrollTrigger: {
            trigger: stackStage,
            start: "top 45%",
            end: "bottom 20%",
            scrub: 0.7,
          },
        });

        if (layer2) {
          stackTl.fromTo(
            layer2,
            { z: -150, y: -42, rotationX: 8, opacity: 0.35 },
            { z: -90, y: -22, rotationX: 3, opacity: 0.65, duration: 0.45 },
            0,
          );
        }
        if (layer1) {
          stackTl.fromTo(
            layer1,
            { z: -80, y: -20, rotationX: 5, opacity: 0.55 },
            { z: -42, y: -10, rotationX: 1.5, opacity: 0.85, duration: 0.45 },
            0,
          );
        }

        // Cursor glides to "Summer offers", clicks with ripple, and updates URL bar.
        if (cursor && summerLink) {
          stackTl
            .fromTo(
              cursor,
              { x: -160, y: 120, opacity: 0, scale: 1 },
              { x: 0, y: 0, opacity: 1, duration: 0.32, ease: "power2.out" },
              0.15,
            )
            .to(
              summerLink,
              {
                borderColor: "rgba(245, 245, 245, 0.75)",
                backgroundColor: "rgba(255, 255, 255, 0.1)",
                duration: 0.14,
              },
              0.44,
            )
            .to(cursor, { scale: 0.84, duration: 0.08, ease: "power2.in" }, 0.52)
            .to(cursor, { scale: 1, duration: 0.1, ease: "power2.out" }, 0.6);

          if (ripple) {
            stackTl.fromTo(
              ripple,
              { scale: 0.2, opacity: 0.9 },
              { scale: 2.2, opacity: 0, duration: 0.28, ease: "power2.out" },
              0.54,
            );
          }
          if (urlTarget) {
            stackTl.fromTo(
              urlTarget,
              { opacity: 0, y: 4 },
              { opacity: 1, y: 0, duration: 0.18, ease: "power1.out" },
              0.62,
            );
          }
        }
      }

      // Chapter 03: Perspective transformation into metallic 404 stage.
      const stage404 = root.querySelector<HTMLElement>("[data-404-stage]");
      if (stage404) {
        gsap.fromTo(
          stage404,
          { rotationX: 9, z: -170, scale: 0.93, opacity: 0.32 },
          {
            rotationX: 0,
            z: 0,
            scale: 1,
            opacity: 1,
            ease: "power2.out",
            scrollTrigger: {
              trigger: stage404,
              start: "top 88%",
              end: "top 34%",
              scrub: 0.75,
            },
          },
        );
      }

      // Chapter 04: Floating 3D code editor + sequential Playwright code lines.
      const editorStage = root.querySelector<HTMLElement>("[data-editor-stage]");
      const editorCard = root.querySelector<HTMLElement>("[data-editor-card]");
      const codeLines = root.querySelectorAll<HTMLElement>("[data-code-line]");

      if (editorStage && editorCard) {
        gsap.fromTo(
          editorCard,
          { rotationY: -12, rotationX: 8, z: -120, opacity: 0.35 },
          {
            rotationY: -3,
            rotationX: 2,
            z: 0,
            opacity: 1,
            ease: "power2.out",
            scrollTrigger: {
              trigger: editorStage,
              start: "top 86%",
              end: "top 36%",
              scrub: 0.75,
            },
          },
        );

        const onMove = (event: PointerEvent) => {
          if (event.pointerType === "touch") return;
          const rect = editorStage.getBoundingClientRect();
          const nx = ((event.clientX - rect.left) / rect.width - 0.5) * 2;
          const ny = ((event.clientY - rect.top) / rect.height - 0.5) * 2;
          gsap.to(editorCard, {
            rotationY: nx * 5 - 2,
            rotationX: -ny * 4 + 1.5,
            duration: 0.45,
            ease: "power2.out",
            overwrite: "auto",
          });
        };
        const onLeave = () => {
          gsap.to(editorCard, {
            rotationY: -3,
            rotationX: 2,
            duration: 0.6,
            ease: "power2.out",
            overwrite: "auto",
          });
        };
        editorStage.addEventListener("pointermove", onMove);
        editorStage.addEventListener("pointerleave", onLeave);
        editorPointerCleanup = () => {
          editorStage.removeEventListener("pointermove", onMove);
          editorStage.removeEventListener("pointerleave", onLeave);
        };
      }

      if (codeLines.length > 0 && editorStage) {
        gsap.fromTo(
          codeLines,
          { opacity: 0.18, x: -16 },
          {
            opacity: 1,
            x: 0,
            stagger: 0.08,
            ease: "power2.out",
            scrollTrigger: {
              trigger: editorStage,
              start: "top 72%",
              end: "center 40%",
              scrub: 0.6,
            },
          },
        );
      }

      // Finale: Cinematic transition into the website scanning interface.
      const scanPortal = root.querySelector<HTMLElement>("[data-scan-portal]");
      if (scanPortal) {
        gsap.fromTo(
          scanPortal,
          { scale: 0.93, y: 42, opacity: 0.3 },
          {
            scale: 1,
            y: 0,
            opacity: 1,
            ease: "power2.out",
            scrollTrigger: {
              trigger: scanPortal,
              start: "top 90%",
              end: "top 45%",
              scrub: 0.75,
            },
          },
        );
      }

      return () => {
        editorPointerCleanup?.();
      };
    },
    root,
  );

  // Mobile (<= 920px): keep natural scroll without pinning, animate lightweight entrances.
  media.add(
    "(max-width: 920px) and (prefers-reduced-motion: no-preference)",
    () => {
      const targets = root.querySelectorAll<HTMLElement>(
        "[data-stack-stage], [data-404-stage], [data-editor-stage], [data-scan-portal]",
      );
      targets.forEach((el) => {
        gsap.fromTo(
          el,
          { y: 24, opacity: 0.35 },
          {
            y: 0,
            opacity: 1,
            duration: 0.65,
            ease: "power2.out",
            clearProps: "transform,opacity",
            scrollTrigger: { trigger: el, start: "top 88%", once: true },
          },
        );
      });

      const codeLines = root.querySelectorAll<HTMLElement>("[data-code-line]");
      const editorStage = root.querySelector<HTMLElement>("[data-editor-stage]");
      if (codeLines.length > 0 && editorStage) {
        gsap.fromTo(
          codeLines,
          { opacity: 0.25, x: -10 },
          {
            opacity: 1,
            x: 0,
            duration: 0.45,
            stagger: 0.05,
            ease: "power2.out",
            scrollTrigger: { trigger: editorStage, start: "top 82%", once: true },
          },
        );
      }
    },
    root,
  );

  return () => {
    root.removeEventListener("click", onAnchorClick);
    media.revert();
  };
}
