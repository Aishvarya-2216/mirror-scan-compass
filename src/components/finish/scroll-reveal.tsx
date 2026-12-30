import type { ReactNode } from "react";

export function ScrollReveal({ children }: { children: ReactNode }) {
  return (
    <div className="rb-scroll-reveal">
      <span className="sr-only">{children}</span>
      <div className="rb-scroll-reveal-text" aria-hidden="true">
        {children}
      </div>
    </div>
  );
}
