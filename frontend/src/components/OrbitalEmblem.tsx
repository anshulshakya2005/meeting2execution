import { useState } from "react";
import { Pause, Play } from "lucide-react";

interface Props {
  size?: "sm" | "md" | "lg";
  showControls?: boolean;
  label?: string;
}

/**
 * GitHub Hall-of-Fame / Universe inspired glowing orbital emblem
 * with compositor-friendly elliptical ring & satellite animations.
 */
function OrbitalEmblem({
  size = "lg",
  showControls = false,
  label = "Meeting2Execution orbital badge",
}: Props) {
  const [paused, setPaused] = useState(false);

  return (
    <div
      className={`orbital-wrap orbital-${size} ${paused ? "orbital-paused" : ""}`}
      role="img"
      aria-label={label}
    >
      <div className="orbital-ambient-glow" aria-hidden="true" />

      {/* Tilted elliptical orbits mirroring the cosmic GitHub badge */}
      <div className="orbital-ring ring-outer-a" aria-hidden="true">
        <span className="orbital-dot dot-primary" />
      </div>
      <div className="orbital-ring ring-outer-b" aria-hidden="true">
        <span className="orbital-dot dot-blue" />
      </div>
      <div className="orbital-ring ring-outer-c" aria-hidden="true" />

      {/* Inner glass halo & crisp geometric core */}
      <div className="orbital-glass" aria-hidden="true">
        <div className="orbital-core">
          <svg
            viewBox="0 0 64 64"
            className="orbital-pixel-mark"
            aria-hidden="true"
          >
            <rect x="24" y="10" width="16" height="16" rx="2" />
            <rect x="10" y="24" width="44" height="16" rx="2" />
            <rect x="24" y="38" width="16" height="16" rx="2" />
          </svg>
        </div>
      </div>

      {showControls && (
        <button
          type="button"
          className="orbital-toggle"
          onClick={() => setPaused((p) => !p)}
          title={paused ? "Resume animation" : "Pause animation"}
          aria-label={paused ? "Play orbital animation" : "Pause orbital animation"}
        >
          {paused ? <Play size={12} /> : <Pause size={12} />}
        </button>
      )}
    </div>
  );
}

export default OrbitalEmblem;
