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
  return (
    <div className={`sliced-text ${className}`} role="img" aria-label={text}>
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
