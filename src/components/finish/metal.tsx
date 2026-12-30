import type { ReactNode } from "react";

// Adaptations of Magic UI's Shiny Button and Shine Border. Sweep once on
// intent and leave the text fully opaque. No continuous dashboard loops.
export function MirrorMetalButton({ children }: { children: ReactNode }) {
  return (
    <button type="submit" className="metal-button">
      {children}
      <span aria-hidden="true" className="machine-shine" />
    </button>
  );
}

export function ShineBorder() {
  return <span aria-hidden="true" className="shine-border" />;
}
