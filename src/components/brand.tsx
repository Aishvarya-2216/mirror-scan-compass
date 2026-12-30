import { Link } from "@tanstack/react-router";
import { assetUrl } from "@/lib/asset";

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <Link to="/" className="brand" aria-label="MIRROR home">
      <span className="brand-mark">
        <img src={assetUrl("mirror.svg")} alt="" width="44" height="38" />
      </span>
      {!compact && (
        <img
          className="wordmark"
          src={assetUrl("mirror-wordmark.svg")}
          alt="MIRROR"
          width="113"
          height="16"
        />
      )}
    </Link>
  );
}
