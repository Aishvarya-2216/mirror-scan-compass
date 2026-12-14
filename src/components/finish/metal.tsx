import { useRef, useEffect, type ReactNode } from "react";
import { motion, useReducedMotion, useSpring, useTransform } from "motion/react";

// Adaptations of Magic UI's Shiny Button and Shine Border. Sweep once on
// intent and leave the text fully opaque. No continuous dashboard loops.
export function MirrorMetalButton({ children }: { children: ReactNode }) {
  const still = useReducedMotion();
  return (
    <motion.button
      type="submit"
      className="metal-button"
      initial={false}
      animate={{ "--x": "120%" }}
      whileHover={still ? {} : { "--x": "-40%" }}
      whileTap={still ? {} : { scale: 0.98 }}
      transition={{
        duration: 0.62,
        ease: "easeOut",
        scale: { type: "spring", stiffness: 260, damping: 22 },
      }}
    >
      {children}
      <span aria-hidden="true" className="machine-shine" />
    </motion.button>
  );
}

export function ShineBorder() {
  return <span aria-hidden="true" className="shine-border" />;
}

// Motion Primitives Spotlight. Parent layout is controlled by the card.
// A pointer listener lives only on this card and moves a composited layer.
export function MirrorSpotlight() {
  const ref = useRef<HTMLDivElement>(null);
  const still = useReducedMotion();
  const mouseX = useSpring(0, { bounce: 0, duration: 260 });
  const mouseY = useSpring(0, { bounce: 0, duration: 260 });
  const x = useTransform(mouseX, (value) => value - 120);
  const y = useTransform(mouseY, (value) => value - 120);
  useEffect(() => {
    const card = ref.current?.parentElement;
    if (!card || still) return;
    function move(event: PointerEvent) {
      const rect = (event.currentTarget as HTMLElement).getBoundingClientRect();
      mouseX.set(event.clientX - rect.left);
      mouseY.set(event.clientY - rect.top);
    }
    card.addEventListener("pointermove", move);
    return () => card.removeEventListener("pointermove", move);
  }, [still, mouseX, mouseY]);
  return <motion.div className="metric-spotlight" aria-hidden="true" ref={ref} style={{ x, y }} />;
}
