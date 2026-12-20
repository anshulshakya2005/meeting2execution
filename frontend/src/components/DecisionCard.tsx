
import { CheckCircle2 } from "lucide-react";
import type { Decision } from "../services/api";

function DecisionCard({ decision }: { decision: Decision }) {
  return (
    <div className="content-card decision-card">
      <div className="card-row">
        <h3>{decision.decision_text}</h3>
        <CheckCircle2 size={20} />
      </div>

      <p className="evidence-label">Supporting evidence</p>
      <blockquote>
        {decision.evidence || "No evidence available"}
      </blockquote>
    </div>
  );
}

export default DecisionCard;
