
import type { LucideIcon } from "lucide-react";

interface Props {
  title: string;
  value: number;
  icon: LucideIcon;
  description: string;
}

function SummaryCard({
  title,
  value,
  icon: Icon,
  description,
}: Props) {
  return (
    <div className="summary-card">
      <div className="summary-top">
        <span>{title}</span>
        <Icon size={22} />
      </div>

      <h2>{value}</h2>
      <p>{description}</p>
    </div>
  );
}

export default SummaryCard;
