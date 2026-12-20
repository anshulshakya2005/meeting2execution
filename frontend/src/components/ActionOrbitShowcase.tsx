import { useState } from "react";
import {
  AlertTriangle,
  Brain,
  CheckCheck,
  Copy,
  GitBranch,
  GitMerge,
  GitPullRequest,
  ListChecks,
  Pause,
  Play,
  Send,
  ShieldCheck,
  Sparkles,
  UploadCloud,
} from "lucide-react";

import OrbitalEmblem from "./OrbitalEmblem";

interface OrbitAction {
  label: string;
  tone: "green" | "blue" | "purple" | "amber" | "red";
  angle: number; // degrees
  icon: typeof Brain;
}

const OUTER_ACTIONS: OrbitAction[] = [
  { label: "Upload Transcripts", tone: "green", angle: 0, icon: UploadCloud },
  { label: "Semantic Search", tone: "blue", angle: 60, icon: Brain },
  { label: "Duplicate Detection", tone: "amber", angle: 120, icon: Copy },
  { label: "GitHub & Jira Sync", tone: "green", angle: 180, icon: Send },
  { label: "PR Auto-Complete", tone: "purple", angle: 240, icon: GitPullRequest },
  { label: "JWT + RBAC Auth", tone: "blue", angle: 300, icon: ShieldCheck },
];

const INNER_ACTIONS: OrbitAction[] = [
  { label: "Task Extraction", tone: "green", angle: 30, icon: ListChecks },
  { label: "Decision Recall", tone: "blue", angle: 120, icon: GitBranch },
  { label: "Ambiguity Flags", tone: "red", angle: 210, icon: AlertTriangle },
  { label: "DAG Dependencies", tone: "amber", angle: 300, icon: GitMerge },
];

const EXTRA_HIGHLIGHTS = [
  { label: "Context Acceptance Criteria", icon: Sparkles },
  { label: "Human Approval Gate", icon: CheckCheck },
];

/**
 * Interactive orbital map of every Meeting2Execution capability,
 * rendered upright with counter-rotation so labels remain readable.
 */
function ActionOrbitShowcase() {
  const [paused, setPaused] = useState(false);

  return (
    <div className="auth-showcase">
      <div className="showcase-top">
        <p className="eyebrow">MEETING2EXECUTION PLATFORM</p>
        <button
          type="button"
          className="orbit-control-btn"
          onClick={() => setPaused((p) => !p)}
          aria-label={paused ? "Resume orbit animation" : "Pause orbit animation"}
        >
          {paused ? <Play size={12} /> : <Pause size={12} />}
          <span>{paused ? "Play" : "Pause"}</span>
        </button>
      </div>

      <h2>Every workflow, orbiting one workspace</h2>

      <div
        className={`action-orbit-stage ${paused ? "orbit-paused" : ""}`}
        aria-label="Orbital diagram showing all actions available in Meeting2Execution"
      >
        {/* Decorative concentric orbit guide rings */}
        <div className="orbit-guide orbit-guide-outer" aria-hidden="true" />
        <div className="orbit-guide orbit-guide-inner" aria-hidden="true" />

        {/* Central glowing orbital emblem */}
        <div className="orbit-center-emblem">
          <OrbitalEmblem size="md" label="Meeting2Execution core emblem" />
        </div>

        {/* Outer ring — 6 actions orbiting clockwise */}
        <div className="orbit-rotor orbit-rotor-outer">
          {OUTER_ACTIONS.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.label}
                className="orbit-arm orbit-arm-outer"
                style={{ ["--arm-angle" as any]: `${item.angle}deg` }}
              >
                <div className="orbit-counter-outer">
                  <span className={`orbit-chip tone-${item.tone}`}>
                    <Icon size={12} />
                    <span>{item.label}</span>
                  </span>
                </div>
              </div>
            );
          })}
        </div>

        {/* Inner ring — 4 actions orbiting counter-clockwise */}
        <div className="orbit-rotor orbit-rotor-inner">
          {INNER_ACTIONS.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.label}
                className="orbit-arm orbit-arm-inner"
                style={{ ["--arm-angle" as any]: `${item.angle}deg` }}
              >
                <div className="orbit-counter-inner">
                  <span className={`orbit-chip tone-${item.tone}`}>
                    <Icon size={12} />
                    <span>{item.label}</span>
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Extra action badges + compact accessible summary */}
      <div className="showcase-extra-pills">
        {EXTRA_HIGHLIGHTS.map((item) => {
          const Icon = item.icon;
          return (
            <span key={item.label} className="flag-badge decision-ref">
              <Icon size={12} /> {item.label}
            </span>
          );
        })}
      </div>

      <p className="muted-text showcase-caption">
        Hover over the orbit to pause and explore every action available inside
        Meeting2Execution.
      </p>
    </div>
  );
}

export default ActionOrbitShowcase;
