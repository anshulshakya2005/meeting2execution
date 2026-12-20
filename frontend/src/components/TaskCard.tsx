import { useEffect, useState } from "react";
import {
  Check,
  X,
  Pencil,
  Save,
  Sparkles,
  Copy,
  AlertTriangle,
  LoaderCircle,
  GitBranch,
  ExternalLink,
  Eye,
  Send,
  RefreshCw,
  GitMerge,
} from "lucide-react";

import {
  updateTask,
  approveTask,
  rejectTask,
  dismissTaskDuplicate,
  generateTaskAcceptanceCriteria,
  previewTaskExecution,
  executeTask,
  retryExecution,
  type Task,
  type TaskUpdateData,
} from "../services/api";

import StatusBadge from "./StatusBadge";

interface Props {
  task: Task;
  onUpdate: (id: number, status: string) => void;
}

function TaskCard({ task, onUpdate }: Props) {
  const [isEditing, setIsEditing] = useState(false);
  const [loading, setLoading] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [executing, setExecuting] = useState<string | null>(null);
  const [showRejectBox, setShowRejectBox] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [previewData, setPreviewData] = useState<any | null>(null);
  const [actionMsg, setActionMsg] = useState("");
  const [error, setError] = useState("");

  const [title, setTitle] = useState(task.title);
  const [description, setDescription] = useState(task.description || "");
  const [assignee, setAssignee] = useState(task.assignee || "");
  const [deadline, setDeadline] = useState(task.deadline || "");
  const [criteria, setCriteria] = useState(
    (task.acceptance_criteria || []).join("\n")
  );

  useEffect(() => {
    if (!isEditing) {
      setTitle(task.title);
      setDescription(task.description || "");
      setAssignee(task.assignee || "");
      setDeadline(task.deadline || "");
      setCriteria((task.acceptance_criteria || []).join("\n"));
    }
  }, [task, isEditing]);

  const handleSave = async () => {
    if (!title.trim()) {
      setError("Title cannot be empty");
      return;
    }

    const data: TaskUpdateData = {
      title: title.trim(),
      description,
      assignee,
      deadline: deadline || null,
      acceptance_criteria: criteria
        .split("\n")
        .map((item) => item.trim())
        .filter((item) => item !== ""),
    };

    try {
      setLoading(true);
      setError("");
      await updateTask(task.id, data);
      setIsEditing(false);
      onUpdate(task.id, "unchanged");
    } catch (err: any) {
      setError(err.response?.data?.detail || "Failed to update task");
    } finally {
      setLoading(false);
    }
  };

  const handleCancel = () => {
    setTitle(task.title);
    setDescription(task.description || "");
    setAssignee(task.assignee || "");
    setDeadline(task.deadline || "");
    setCriteria((task.acceptance_criteria || []).join("\n"));
    setError("");
    setIsEditing(false);
  };

  const handleApprove = async () => {
    try {
      setLoading(true);
      setError("");
      await approveTask(task.id);
      setActionMsg("Task approved for execution.");
      onUpdate(task.id, "unchanged");
    } catch (err: any) {
      setError(err.response?.data?.detail || "Failed to approve task");
    } finally {
      setLoading(false);
    }
  };

  const handleReject = async () => {
    try {
      setLoading(true);
      setError("");
      await rejectTask(task.id, rejectReason.trim() || undefined);
      setShowRejectBox(false);
      setRejectReason("");
      onUpdate(task.id, "unchanged");
    } catch (err: any) {
      setError(err.response?.data?.detail || "Failed to reject task");
    } finally {
      setLoading(false);
    }
  };

  const handleDismissDuplicate = async () => {
    try {
      setLoading(true);
      setError("");
      await dismissTaskDuplicate(task.id);
      onUpdate(task.id, "unchanged");
    } catch (err: any) {
      setError(err.response?.data?.detail || "Failed to dismiss duplicate flag");
    } finally {
      setLoading(false);
    }
  };

  const handleMarkClarified = async () => {
    try {
      setLoading(true);
      setError("");
      await updateTask(task.id, { is_ambiguous: false });
      onUpdate(task.id, "unchanged");
    } catch (err: any) {
      setError(err.response?.data?.detail || "Failed to update ambiguity status");
    } finally {
      setLoading(false);
    }
  };

  const handleGenerateCriteria = async () => {
    try {
      setGenerating(true);
      setError("");
      await generateTaskAcceptanceCriteria(task.id);
      onUpdate(task.id, "unchanged");
    } catch (err: any) {
      setError(
        err.response?.data?.detail || "Failed to generate acceptance criteria"
      );
    } finally {
      setGenerating(false);
    }
  };

  const handlePreview = async (provider: "github" | "jira") => {
    try {
      setError("");
      const data = await previewTaskExecution(task.id, provider);
      setPreviewData(data);
    } catch (err: any) {
      setError(err.response?.data?.detail || "Failed to load payload preview");
    }
  };

  const handleExecute = async (provider: "github" | "jira", force = false) => {
    try {
      setExecuting(provider);
      setError("");
      setActionMsg("");
      const res = await executeTask(task.id, provider, force);
      setActionMsg(res.message || `Executed on ${provider}`);
      onUpdate(task.id, "unchanged");
    } catch (err: any) {
      setError(err.response?.data?.detail || `Failed to execute on ${provider}`);
    } finally {
      setExecuting(null);
    }
  };

  const handleRetry = async (executionId: number) => {
    try {
      setExecuting("retry");
      setError("");
      const res = await retryExecution(executionId);
      setActionMsg(res.message || "Retry completed.");
      onUpdate(task.id, "unchanged");
    } catch (err: any) {
      setError(err.response?.data?.detail || "Retry failed");
    } finally {
      setExecuting(null);
    }
  };

  const latestExecs = task.executions || [];
  const githubExec = latestExecs.find((e) => e.provider === "github");
  const jiraExec = latestExecs.find((e) => e.provider === "jira");

  return (
    <div className="content-card">
      {isEditing ? (
        <>
          <h3>Edit Task</h3>

          <label className="field-label">Title</label>
          <input
            className="text-input"
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />

          <label className="field-label">Description</label>
          <textarea
            className="text-input"
            rows={3}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />

          <label className="field-label">Assignee</label>
          <input
            className="text-input"
            type="text"
            value={assignee}
            onChange={(e) => setAssignee(e.target.value)}
          />

          <label className="field-label">Deadline</label>
          <input
            className="text-input"
            type="date"
            value={deadline}
            onChange={(e) => setDeadline(e.target.value)}
          />

          <label className="field-label">Acceptance Criteria (one per line)</label>
          <textarea
            className="text-input"
            rows={4}
            value={criteria}
            onChange={(e) => setCriteria(e.target.value)}
            placeholder="Enter one criterion per line"
          />

          {error && <p className="error-text">{error}</p>}

          <div className="action-buttons">
            <button className="primary-btn" onClick={handleSave} disabled={loading}>
              <Save size={16} />
              {loading ? "Saving..." : "Save Changes"}
            </button>

            <button className="secondary-btn" onClick={handleCancel} disabled={loading}>
              Cancel
            </button>
          </div>
        </>
      ) : (
        <>
          <div className="card-row">
            <div className="title-with-flags">
              <h3>
                <span className="muted-text">#{task.id}</span> {task.title}
              </h3>
              <div className="flag-row">
                {task.is_possible_duplicate && (
                  <span className="flag-badge duplicate">
                    <Copy size={12} /> Possible Duplicate
                    {task.duplicate_similarity != null
                      ? ` (${Math.round(task.duplicate_similarity * 100)}%)`
                      : ""}
                  </span>
                )}
                {task.is_ambiguous && (
                  <span className="flag-badge ambiguous">
                    <AlertTriangle size={12} /> Needs Clarification
                  </span>
                )}
                {task.related_decision_ids?.map((did) => (
                  <span key={did} className="flag-badge decision-ref">
                    <GitBranch size={12} /> Decision #{did}
                  </span>
                ))}
                {task.blocked_by?.map((dep) => (
                  <span key={dep.task_id} className="flag-badge readiness-blocked">
                    <GitMerge size={12} /> Blocked by #{dep.task_id}
                  </span>
                ))}
                {githubExec?.status === "succeeded" && (
                  <a
                    href={githubExec.external_issue_url || "#"}
                    target="_blank"
                    rel="noreferrer"
                    className="flag-badge src-decision"
                  >
                    GitHub {githubExec.external_issue_key}
                    {githubExec.is_mock ? " (mock)" : ""}
                    <ExternalLink size={11} />
                  </a>
                )}
                {jiraExec?.status === "succeeded" && (
                  <a
                    href={jiraExec.external_issue_url || "#"}
                    target="_blank"
                    rel="noreferrer"
                    className="flag-badge src-decision"
                  >
                    Jira {jiraExec.external_issue_key}
                    {jiraExec.is_mock ? " (mock)" : ""}
                    <ExternalLink size={11} />
                  </a>
                )}
                {task.pull_requests?.map((pr) => (
                  <a
                    key={pr.id}
                    href={pr.url}
                    target="_blank"
                    rel="noreferrer"
                    className={`flag-badge pr-${pr.state}`}
                  >
                    PR #{pr.pr_number} ({pr.state})
                    {pr.is_mock ? " mock" : ""}
                    <ExternalLink size={11} />
                  </a>
                ))}
              </div>
            </div>
            <StatusBadge status={task.status} />
          </div>

          <p className="task-desc">{task.description}</p>

          <div className="task-meta">
            <span>Assignee: {task.assignee || "Unassigned"}</span>
            <span>Deadline: {task.deadline || "Not specified"}</span>
            {task.confidence != null && (
              <span>Confidence: {Math.round(task.confidence * 100)}%</span>
            )}
            {task.approved_by && (
              <span>Approved by: {task.approved_by}</span>
            )}
            {task.rejection_reason && (
              <span>Rejection reason: {task.rejection_reason}</span>
            )}
          </div>

          {task.is_possible_duplicate && (
            <div className="alert-box duplicate-box">
              <div>
                <strong>Possible Duplicate Detected</strong>
                <p>
                  {task.duplicate_reason ||
                    `Matches task #${task.duplicate_of_task_id}${
                      task.duplicate_of_title ? `: "${task.duplicate_of_title}"` : ""
                    }`}
                </p>
              </div>
              <button
                className="secondary-btn small-btn"
                onClick={handleDismissDuplicate}
                disabled={loading}
              >
                Dismiss
              </button>
            </div>
          )}

          {task.is_ambiguous && (
            <div className="alert-box ambiguous-box">
              <div>
                <strong>Ambiguity Detected</strong>
                {task.ambiguity_reasons && task.ambiguity_reasons.length > 0 && (
                  <ul>
                    {task.ambiguity_reasons.map((reason, idx) => (
                      <li key={idx}>{reason}</li>
                    ))}
                  </ul>
                )}
                {task.clarifying_questions &&
                  task.clarifying_questions.length > 0 && (
                    <>
                      <p className="clarify-label">Suggested clarifying questions:</p>
                      <ul>
                        {task.clarifying_questions.map((q, idx) => (
                          <li key={idx}>{q}</li>
                        ))}
                      </ul>
                    </>
                  )}
              </div>
              <button
                className="secondary-btn small-btn"
                onClick={handleMarkClarified}
                disabled={loading}
              >
                Mark Clarified
              </button>
            </div>
          )}

          {latestExecs
            .filter((e) => e.status === "failed")
            .map((ex) => (
              <div key={ex.id} className="alert-box ambiguous-box">
                <div>
                  <strong>
                    {ex.provider.toUpperCase()} execution failed (attempt{" "}
                    {ex.attempt_count}/{ex.max_attempts})
                  </strong>
                  <p>{ex.last_error}</p>
                </div>
                <button
                  className="secondary-btn small-btn"
                  disabled={executing !== null}
                  onClick={() => handleRetry(ex.id)}
                >
                  <RefreshCw size={12} /> Retry
                </button>
              </div>
            ))}

          {task.evidence && <blockquote>{task.evidence}</blockquote>}

          <div className="criteria-header">
            <h4>Acceptance Criteria</h4>
            <button
              className="secondary-btn small-btn"
              onClick={handleGenerateCriteria}
              disabled={generating}
            >
              {generating ? (
                <>
                  <LoaderCircle className="spin" size={14} /> Generating...
                </>
              ) : (
                <>
                  <Sparkles size={14} /> Generate from Context
                </>
              )}
            </button>
          </div>

          {task.acceptance_criteria_context && (
            <p className="criteria-context">{task.acceptance_criteria_context}</p>
          )}

          {task.acceptance_criteria?.length ? (
            <ul className="criteria-list">
              {task.acceptance_criteria.map((item, index) => (
                <li key={index}>{item}</li>
              ))}
            </ul>
          ) : (
            <p className="muted-text">
              No acceptance criteria added yet. Click &ldquo;Generate from Context&rdquo;
              to create testable criteria from project decisions.
            </p>
          )}

          {previewData && (
            <div className="preview-box">
              <div className="card-row">
                <strong>
                  {previewData.provider.toUpperCase()} Execution Preview
                  {previewData.mock_mode ? " (Mock)" : " (Live)"}
                </strong>
                <button
                  className="secondary-btn small-btn"
                  onClick={() => setPreviewData(null)}
                >
                  Close
                </button>
              </div>
              {previewData.warnings?.length > 0 && (
                <ul className="preview-warnings">
                  {previewData.warnings.map((w: string, i: number) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              )}
              <pre>{JSON.stringify(previewData.payload, null, 2)}</pre>
            </div>
          )}

          {showRejectBox && (
            <div className="inline-form" style={{ marginTop: 12 }}>
              <input
                className="text-input"
                placeholder="Optional rejection reason..."
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
              />
              <button className="reject-btn" onClick={handleReject} disabled={loading}>
                Confirm Reject
              </button>
              <button
                className="secondary-btn small-btn"
                onClick={() => setShowRejectBox(false)}
              >
                Cancel
              </button>
            </div>
          )}

          {actionMsg && <p className="success-text" style={{ marginTop: 12 }}>{actionMsg}</p>}
          {error && <p className="error-text">{error}</p>}

          <div className="action-buttons" style={{ flexWrap: "wrap" }}>
            <button className="secondary-btn" onClick={() => setIsEditing(true)}>
              <Pencil size={16} /> Edit
            </button>

            {task.status === "pending_review" && (
              <>
                <button
                  className="approve-btn"
                  onClick={handleApprove}
                  disabled={loading}
                >
                  <Check size={16} /> Approve
                </button>

                <button
                  className="reject-btn"
                  onClick={() => setShowRejectBox(true)}
                  disabled={loading}
                >
                  <X size={16} /> Reject
                </button>
              </>
            )}

            <button
              className="secondary-btn"
              onClick={() => handlePreview("github")}
            >
              <Eye size={15} /> Preview GH
            </button>
            <button
              className="secondary-btn"
              onClick={() => handlePreview("jira")}
            >
              <Eye size={15} /> Preview Jira
            </button>

            {task.status === "approved" && (
              <>
                <button
                  className="primary-btn small-btn"
                  disabled={executing !== null}
                  onClick={() =>
                    handleExecute(
                      "github",
                      Boolean(task.is_possible_duplicate || task.is_ambiguous)
                    )
                  }
                >
                  {executing === "github" ? (
                    <LoaderCircle className="spin" size={14} />
                  ) : (
                    <Send size={14} />
                  )}
                  Push to GitHub
                </button>
                <button
                  className="secondary-btn small-btn"
                  disabled={executing !== null}
                  onClick={() =>
                    handleExecute(
                      "jira",
                      Boolean(task.is_possible_duplicate || task.is_ambiguous)
                    )
                  }
                >
                  {executing === "jira" ? (
                    <LoaderCircle className="spin" size={14} />
                  ) : (
                    <Send size={14} />
                  )}
                  Push to Jira
                </button>
              </>
            )}
          </div>
        </>
      )}
    </div>
  );
}

export default TaskCard;
