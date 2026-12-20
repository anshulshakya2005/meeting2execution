import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import {
  GitBranch,
  Copy,
  AlertTriangle,
  CheckCheck,
  Play,
  LoaderCircle,
} from "lucide-react";

import {
  getMeeting,
  updateTaskStatus,
  approveAllMeetingTasks,
  executeMeetingApproved,
  type MeetingDetails as MeetingData,
} from "../services/api";

import TaskCard from "../components/TaskCard";
import DecisionCard from "../components/DecisionCard";

function MeetingDetails() {
  const { id } = useParams();
  const [meeting, setMeeting] = useState<MeetingData | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [banner, setBanner] = useState("");
  const [error, setError] = useState("");

  const loadMeeting = async () => {
    try {
      const data = await getMeeting(Number(id));
      setMeeting(data);
    } catch {
      setError("Could not load meeting details.");
    }
  };

  useEffect(() => {
    loadMeeting();
  }, [id]);

  const handleUpdate = async (taskId: number, status: string) => {
    try {
      if (status !== "unchanged") {
        await updateTaskStatus(taskId, status);
      }
      await loadMeeting();
    } catch {
      setError("Could not update task.");
    }
  };

  const handleApproveClean = async () => {
    try {
      setBusyAction("approve");
      setError("");
      const res = await approveAllMeetingTasks(Number(id), false);
      setBanner(
        `Approved ${res.approved_count} clean task(s). Skipped ${res.skipped_flagged_tasks.length} flagged task(s).`
      );
      await loadMeeting();
    } catch (err: any) {
      setError(err.response?.data?.detail || "Could not approve tasks.");
    } finally {
      setBusyAction(null);
    }
  };

  const handleExecuteApproved = async (provider: "github" | "jira") => {
    try {
      setBusyAction(provider);
      setError("");
      const res = await executeMeetingApproved(Number(id), provider, false);
      const s = res.summary;
      setBanner(
        `${provider.toUpperCase()} ordered execution: ${s.created} created, ${s.already_synced} already synced, ${s.skipped} skipped, ${s.failed} failed.`
      );
      await loadMeeting();
    } catch (err: any) {
      setError(err.response?.data?.detail || `Failed to execute on ${provider}.`);
    } finally {
      setBusyAction(null);
    }
  };

  if (error && !meeting) return <div className="page">{error}</div>;
  if (!meeting) return <div className="page">Loading meeting...</div>;

  const duplicateCount =
    meeting.tasks?.filter((t) => t.is_possible_duplicate).length || 0;
  const ambiguousCount =
    meeting.tasks?.filter((t) => t.is_ambiguous).length || 0;
  const approvedCount =
    meeting.tasks?.filter((t) => t.status === "approved").length || 0;
  const refDecisions = meeting.referenced_historical_decisions || [];

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="eyebrow">
            MEETING DETAILS
            {meeting.project_name ? ` · ${meeting.project_name.toUpperCase()}` : ""}
          </p>
          <h1>{meeting.title}</h1>
          <div className="flag-row">
            {duplicateCount > 0 && (
              <span className="flag-badge duplicate">
                <Copy size={12} /> {duplicateCount} Possible Duplicate
                {duplicateCount > 1 ? "s" : ""}
              </span>
            )}
            {ambiguousCount > 0 && (
              <span className="flag-badge ambiguous">
                <AlertTriangle size={12} /> {ambiguousCount} Need Clarification
              </span>
            )}
          </div>
        </div>

        <div className="action-buttons" style={{ marginTop: 0, flexWrap: "wrap" }}>
          <Link to="/projects" className="secondary-btn small-btn">
            Project Memory
          </Link>
          <Link to="/executions" className="secondary-btn small-btn">
            Dependency Graph
          </Link>
        </div>
      </div>

      {error && <p className="error-text">{error}</p>}
      {banner && <p className="success-text">{banner}</p>}

      <div className="content-card">
        <h2>Meeting Summary</h2>
        <p>{meeting.summary || "No summary available."}</p>

        <div className="action-buttons" style={{ flexWrap: "wrap" }}>
          <button
            className="approve-btn"
            disabled={busyAction !== null}
            onClick={handleApproveClean}
          >
            {busyAction === "approve" ? (
              <LoaderCircle className="spin" size={16} />
            ) : (
              <CheckCheck size={16} />
            )}
            Approve Clean Tasks
          </button>
          <button
            className="primary-btn small-btn"
            disabled={busyAction !== null || approvedCount === 0}
            onClick={() => handleExecuteApproved("github")}
          >
            {busyAction === "github" ? (
              <LoaderCircle className="spin" size={14} />
            ) : (
              <Play size={14} />
            )}
            Execute Approved → GitHub ({approvedCount})
          </button>
          <button
            className="secondary-btn small-btn"
            disabled={busyAction !== null || approvedCount === 0}
            onClick={() => handleExecuteApproved("jira")}
          >
            {busyAction === "jira" ? (
              <LoaderCircle className="spin" size={14} />
            ) : (
              <Play size={14} />
            )}
            Execute Approved → Jira ({approvedCount})
          </button>
        </div>
      </div>

      {refDecisions.length > 0 && (
        <div className="content-card context-panel">
          <div className="card-row">
            <h2>
              <GitBranch size={18} /> Referenced Historical Decisions (
              {refDecisions.length})
            </h2>
          </div>
          <p className="muted-text">
            Prior project decisions used to ground this meeting&apos;s tasks and
            acceptance criteria.
          </p>
          <div className="ref-decision-list">
            {refDecisions.map((d) => (
              <div key={d.id} className="ref-decision-item">
                <div>
                  <span className="flag-badge decision-ref">Decision #{d.id}</span>
                  {d.meeting_title && (
                    <Link
                      to={`/meetings/${d.meeting_id}`}
                      className="source-link"
                    >
                      from {d.meeting_title}
                    </Link>
                  )}
                </div>
                <p>{d.decision_text}</p>
              </div>
            ))}
          </div>
        </div>
      )}

      <h2 className="section-title">
        Decisions ({meeting.decisions?.length || 0})
      </h2>

      {meeting.decisions?.map((decision) => (
        <DecisionCard key={decision.id} decision={decision} />
      ))}

      <h2 className="section-title">
        Action Items ({meeting.tasks?.length || 0})
      </h2>

      {meeting.tasks?.map((task) => (
        <TaskCard key={task.id} task={task} onUpdate={handleUpdate} />
      ))}
    </div>
  );
}

export default MeetingDetails;
