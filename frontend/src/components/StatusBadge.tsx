
interface Props {
  status: string;
}

function StatusBadge({ status }: Props) {
  const normalized = status.toLowerCase();

  return (
    <span className={`status-badge ${normalized}`}>
      {status.replace("_", " ")}
    </span>
  );
}

export default StatusBadge;
