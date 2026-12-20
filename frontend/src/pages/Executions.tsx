import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  CheckCircle2,
  ExternalLink,
  GitMerge,
  LoaderCircle,
  Play,
  PlugZap,
  RefreshCw,
  Trash2,
} from "lucide-react";

import {
  addTaskDependency,
  executeProjectApproved,
  getProjectDependencies,
  getProjectExecutions,
  getProjectIntegrations,
  getProjectPullRequests,
  getProjects,
  removeTaskDependency,
  retryExecution,
  syncProjectPullRequests,
  testProjectIntegration,
  updateProjectIntegration,
  type DependencyGraph,
  type IntegrationConfig,
  type Project,
  type PullRequest,
  type TaskExecution,
} from "../services/api";

function Executions() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [integrations, setIntegrations] = useState<IntegrationConfig[]>([]);
  const [graph, setGraph] = useState<DependencyGraph | null>(null);
  const [executions, setExecutions] = useState<TaskExecution[]>([]);
  const [pullRequests, setPullRequests] = useState<PullRequest[]>([]);
  const [syncingPrs, setSyncingPrs] = useState(false);

  const [testingProvider, setTestingProvider] = useState<string | null>(null);
  const [batchRunning, setBatchRunning] = useState<string | null>(null);
  const [retryingId, setRetryingId] = useState<number | null>(null);

  // Manual dependency form
  const [depTaskId, setDepTaskId] = useState("");
  const [depBlockerId, setDepBlockerId] = useState("");
  const [depReason, setDepReason] = useState("");

  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const loadAll = async (projectId: number) => {
    try {
      setError("");
      const [intRes, graphRes, execRes, prRes] = await Promise.all([
        getProjectIntegrations(projectId),
        getProjectDependencies(projectId),
        getProjectExecutions(projectId),
        getProjectPullRequests(projectId),
      ]);
      setIntegrations(intRes.integrations);
      setGraph(graphRes);
      setExecutions(execRes.executions);
      setPullRequests(prRes.pull_requests);
    } catch {
      setError("Failed to load project integrations and execution data.");
    }
  };

  useEffect(() => {
    getProjects()
      .then((list) => {
        setProjects(list);
        if (list.length > 0) setSelectedId(list[0].id);
      })
      .catch(() => setError("Failed to load projects."));
  }, []);

  useEffect(() => {
    if (selectedId !== null) {
      setMessage("");
      loadAll(selectedId);
    }
  }, [selectedId]);

  const handleSaveIntegration = async (config: IntegrationConfig) => {
    if (!selectedId) return;
    try {
      setError("");
      await updateProjectIntegration(selectedId, config.provider, {
        enabled: config.enabled,
        mock_mode: config.mock_mode,
        github_owner: config.github_owner,
        github_repo: config.github_repo,
        jira_base_url: config.jira_base_url,
        jira_project_key: config.jira_project_key,
        jira_issue_type: config.jira_issue_type,
      });
      setMessage(`Saved ${config.provider.toUpperCase()} configuration.`);
      await loadAll(selectedId);
    } catch (err: any) {
      setError(err.response?.data?.detail || "Failed to save integration.");
    }
  };

  const handleTest = async (provider: "github" | "jira") => {
    if (!selectedId) return;
    try {
      setTestingProvider(provider);
      setError("");
      const res = await testProjectIntegration(selectedId, provider);
      setMessage(
        `${provider.toUpperCase()} connection OK${res.mock_mode ? " (Mock Mode)" : ""}: ${
          res.repo || res.project_key || res.message
        }`
      );
    } catch (err: any) {
      setError(
        err.response?.data?.detail || `${provider.toUpperCase()} connection failed.`
      );
    } finally {
      setTestingProvider(null);
    }
  };

  const handleBatchExecute = async (provider: "github" | "jira") => {
    if (!selectedId) return;
    try {
      setBatchRunning(provider);
      setError("");
      const res = await executeProjectApproved(selectedId, provider, false);
      const s = res.summary;
      setMessage(
        `${provider.toUpperCase()} ordered batch finished: ${s.created} created, ${s.already_synced} already synced, ${s.skipped} skipped, ${s.failed} failed.`
      );
      await loadAll(selectedId);
    } catch (err: any) {
      setError(err.response?.data?.detail || "Batch execution failed.");
    } finally {
      setBatchRunning(null);
    }
  };

  const handleAddEdge = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !depTaskId || !depBlockerId) return;
    try {
      setError("");
      await addTaskDependency(
        Number(depTaskId),
        Number(depBlockerId),
        depReason.trim() || undefined
      );
      setDepReason("");
      setMessage(`Added dependency: Task #${depTaskId} depends on Task #${depBlockerId}.`);
      await loadAll(selectedId);
    } catch (err: any) {
      setError(err.response?.data?.detail || "Could not add dependency.");
    }
  };

  const handleRemoveEdge = async (taskId: number, blockerId: number) => {
    if (!selectedId) return;
    try {
      setError("");
      await removeTaskDependency(taskId, blockerId);
      setMessage(`Removed dependency edge (#${taskId} → #${blockerId}).`);
      await loadAll(selectedId);
    } catch (err: any) {
      setError(err.response?.data?.detail || "Could not remove dependency.");
    }
  };

  const handleRetry = async (executionId: number) => {
    if (!selectedId) return;
    try {
      setRetryingId(executionId);
      setError("");
      const res = await retryExecution(executionId);
      setMessage(res.message || "Retry completed.");
      await loadAll(selectedId);
    } catch (err: any) {
      setError(err.response?.data?.detail || "Retry failed.");
    } finally {
      setRetryingId(null);
    }
  };

  const handleSyncPrs = async () => {
    if (!selectedId) return;
    try {
      setSyncingPrs(true);
      setError("");
      const res = await syncProjectPullRequests(selectedId);
      setMessage(
        `PR sync complete${res.mock_mode ? " (mock)" : ""}: scanned ${res.prs_scanned}, linked ${res.links_synced}, completed ${res.tasks_marked_completed.length} task(s).`
      );
      await loadAll(selectedId);
    } catch (err: any) {
      setError(err.response?.data?.detail || "Failed to sync pull requests.");
    } finally {
      setSyncingPrs(false);
    }
  };

  const patchLocalConfig = (
    provider: "github" | "jira",
    patch: Partial<IntegrationConfig>
  ) => {
    setIntegrations((prev) =>
      prev.map((cfg) => (cfg.provider === provider ? { ...cfg, ...patch } : cfg))
    );
  };

  const maxLayer = graph?.nodes.length
    ? Math.max(...graph.nodes.map((n) => n.layer))
    : 0;
  const layers = Array.from({ length: maxLayer + 1 }, (_, i) => i);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="eyebrow">WEEK 3 · REAL-WORLD INTEGRATIONS</p>
          <h1>Integrations & Execution</h1>
          <p>
            Configure GitHub/Jira targets, inspect the dependency DAG, run ordered
            execution, and audit retries and idempotency.
          </p>
        </div>

        <div className="action-buttons" style={{ marginTop: 0 }}>
          <button
            className="primary-btn"
            disabled={!selectedId || batchRunning !== null}
            onClick={() => handleBatchExecute("github")}
          >
            {batchRunning === "github" ? (
              <LoaderCircle className="spin" size={16} />
            ) : (
              <Play size={16} />
            )}
            Run Approved → GitHub
          </button>
          <button
            className="secondary-btn"
            disabled={!selectedId || batchRunning !== null}
            onClick={() => handleBatchExecute("jira")}
          >
            {batchRunning === "jira" ? (
              <LoaderCircle className="spin" size={16} />
            ) : (
              <Play size={16} />
            )}
            Run Approved → Jira
          </button>
        </div>
      </div>

      {error && <p className="error-text">{error}</p>}
      {message && <p className="success-text">{message}</p>}

      <div className="content-card">
        <h2>Project</h2>
        <div className="project-chips">
          {projects.map((p) => (
            <button
              key={p.id}
              className={`chip-btn ${selectedId === p.id ? "active" : ""}`}
              onClick={() => setSelectedId(p.id)}
            >
              {p.name}
              <span className="chip-count">{p.tasks_count}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="two-col-grid">
        {integrations.map((cfg) => (
          <div key={cfg.provider} className="content-card">
            <div className="card-row">
              <h2>
                <PlugZap size={18} />{" "}
                {cfg.provider === "github" ? "GitHub Issues" : "Jira Cloud v3"}
              </h2>
              <span
                className={`flag-badge ${
                  cfg.mock_mode ? "duplicate" : "src-decision"
                }`}
              >
                {cfg.mock_mode ? "Mock Mode" : "Live API"}
              </span>
            </div>

            {cfg.provider === "github" ? (
              <>
                <label className="field-label">Repository Owner</label>
                <input
                  className="text-input"
                  value={cfg.github_owner || ""}
                  onChange={(e) =>
                    patchLocalConfig("github", { github_owner: e.target.value })
                  }
                />
                <label className="field-label">Repository Name</label>
                <input
                  className="text-input"
                  value={cfg.github_repo || ""}
                  onChange={(e) =>
                    patchLocalConfig("github", { github_repo: e.target.value })
                  }
                />
              </>
            ) : (
              <>
                <label className="field-label">Jira Base URL</label>
                <input
                  className="text-input"
                  value={cfg.jira_base_url || ""}
                  onChange={(e) =>
                    patchLocalConfig("jira", { jira_base_url: e.target.value })
                  }
                />
                <label className="field-label">Project Key</label>
                <input
                  className="text-input"
                  value={cfg.jira_project_key || ""}
                  onChange={(e) =>
                    patchLocalConfig("jira", {
                      jira_project_key: e.target.value.toUpperCase(),
                    })
                  }
                />
                <label className="field-label">Issue Type</label>
                <input
                  className="text-input"
                  value={cfg.jira_issue_type || "Task"}
                  onChange={(e) =>
                    patchLocalConfig("jira", { jira_issue_type: e.target.value })
                  }
                />
              </>
            )}

            <div className="toggle-row">
              <label>
                <input
                  type="checkbox"
                  checked={cfg.mock_mode}
                  onChange={(e) =>
                    patchLocalConfig(cfg.provider, {
                      mock_mode: e.target.checked,
                    })
                  }
                />{" "}
                Mock mode
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={cfg.enabled}
                  onChange={(e) =>
                    patchLocalConfig(cfg.provider, { enabled: e.target.checked })
                  }
                />{" "}
                Enabled
              </label>
            </div>

            <p className="muted-text" style={{ marginTop: 8 }}>
              Credentials in <code>backend/.env</code>:{" "}
              {cfg.has_credentials_in_env ? "configured" : "not set (use mock mode)"}
            </p>

            <div className="action-buttons">
              <button
                className="primary-btn small-btn"
                onClick={() => handleSaveIntegration(cfg)}
              >
                Save Config
              </button>
              <button
                className="secondary-btn small-btn"
                onClick={() => handleTest(cfg.provider)}
                disabled={testingProvider === cfg.provider}
              >
                {testingProvider === cfg.provider ? (
                  <LoaderCircle className="spin" size={14} />
                ) : (
                  <CheckCircle2 size={14} />
                )}
                Test Connection
              </button>
            </div>
          </div>
        ))}
      </div>

      {graph && (
        <div className="content-card">
          <div className="card-row">
            <h2>
              <GitMerge size={18} /> Task Dependency Graph (Ordered DAG)
            </h2>
            <span className="flag-badge decision-ref">
              {graph.edges.length} edge{graph.edges.length === 1 ? "" : "s"}
            </span>
          </div>

          {graph.has_cycle && (
            <div className="alert-box ambiguous-box">
              <strong>
                Cycle detected among tasks: {graph.cycle_nodes.join(", ")}
              </strong>
            </div>
          )}

          <form className="inline-form" onSubmit={handleAddEdge}>
            <select
              className="select-input"
              value={depTaskId}
              onChange={(e) => setDepTaskId(e.target.value)}
            >
              <option value="">Dependent task (waits)...</option>
              {graph.nodes.map((n) => (
                <option key={n.task_id} value={n.task_id}>
                  #{n.task_id} — {n.title}
                </option>
              ))}
            </select>
            <select
              className="select-input"
              value={depBlockerId}
              onChange={(e) => setDepBlockerId(e.target.value)}
            >
              <option value="">Depends on blocker...</option>
              {graph.nodes.map((n) => (
                <option key={n.task_id} value={n.task_id}>
                  #{n.task_id} — {n.title}
                </option>
              ))}
            </select>
            <input
              className="text-input"
              placeholder="Reason (optional)"
              value={depReason}
              onChange={(e) => setDepReason(e.target.value)}
            />
            <button
              className="primary-btn small-btn"
              type="submit"
              disabled={!depTaskId || !depBlockerId}
            >
              Add Edge
            </button>
          </form>

          {graph.nodes.length === 0 ? (
            <p className="muted-text" style={{ marginTop: 14 }}>
              No tasks in this project yet.
            </p>
          ) : (
            <div className="dag-layers">
              {layers.map((layer) => {
                const layerNodes = graph.nodes.filter((n) => n.layer === layer);
                if (!layerNodes.length) return null;
                return (
                  <div key={layer} className="dag-layer">
                    <div className="dag-layer-label">
                      Step {layer + 1}
                    </div>
                    <div className="dag-layer-nodes">
                      {layerNodes.map((n) => (
                        <div key={n.task_id} className="dag-node">
                          <div className="card-row">
                            <Link
                              to={`/meetings/${n.meeting_id}`}
                              className="source-link"
                            >
                              <strong>#{n.task_id}</strong> {n.title}
                            </Link>
                            <span className={`flag-badge readiness-${n.readiness}`}>
                              {n.readiness}
                            </span>
                          </div>
                          {n.blocker_ids.length > 0 && (
                            <div className="dag-blockers">
                              {n.blocker_ids.map((bid) => (
                                <span key={bid} className="dag-edge-pill">
                                  waits on #{bid}
                                  <button
                                    type="button"
                                    onClick={() => handleRemoveEdge(n.task_id, bid)}
                                    title="Remove dependency"
                                  >
                                    <Trash2 size={11} />
                                  </button>
                                </span>
                              ))}
                            </div>
                          )}
                          {n.synced.length > 0 && (
                            <div className="flag-row" style={{ marginTop: 6 }}>
                              {n.synced.map((s, idx) => (
                                <a
                                  key={idx}
                                  href={s.external_issue_url || "#"}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="flag-badge src-decision"
                                >
                                  {s.provider} {s.external_issue_key}
                                  {s.is_mock ? " (mock)" : ""}
                                  <ExternalLink size={11} />
                                </a>
                              ))}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      <div className="content-card">
        <div className="card-row">
          <h2>Pull Request Lifecycle ({pullRequests.length})</h2>
          <button
            className="secondary-btn small-btn"
            disabled={!selectedId || syncingPrs}
            onClick={handleSyncPrs}
          >
            {syncingPrs ? (
              <LoaderCircle className="spin" size={14} />
            ) : (
              <RefreshCw size={14} />
            )}
            Sync PRs from GitHub
          </button>
        </div>

        {pullRequests.length === 0 ? (
          <p className="muted-text">
            No pull requests linked yet. Reference an issue number (e.g.{" "}
            <code>Closes #2</code>) or <code>m2e-task-&lt;id&gt;</code> in a PR
            and click Sync PRs.
          </p>
        ) : (
          <div className="table-wrap">
            <table className="exec-table">
              <thead>
                <tr>
                  <th>PR</th>
                  <th>Linked Task</th>
                  <th>State</th>
                  <th>Branch</th>
                  <th>Author</th>
                </tr>
              </thead>
              <tbody>
                {pullRequests.map((pr) => (
                  <tr key={pr.id}>
                    <td>
                      <a
                        href={pr.url}
                        target="_blank"
                        rel="noreferrer"
                        className="source-link"
                      >
                        #{pr.pr_number} {pr.title}
                        <ExternalLink size={11} style={{ marginLeft: 4 }} />
                      </a>
                    </td>
                    <td>
                      <strong>#{pr.task_id}</strong> {pr.task_title || ""}
                    </td>
                    <td>
                      <span className={`flag-badge pr-${pr.state}`}>
                        {pr.state}
                        {pr.is_mock ? " (mock)" : ""}
                      </span>
                    </td>
                    <td>{pr.branch || "—"}</td>
                    <td>{pr.author || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="content-card">
        <h2>Execution & Audit Log ({executions.length})</h2>
        {executions.length === 0 ? (
          <p className="muted-text">
            No issues executed yet. Approve tasks in a meeting and click Push to
            GitHub or Jira.
          </p>
        ) : (
          <div className="table-wrap">
            <table className="exec-table">
              <thead>
                <tr>
                  <th>Task</th>
                  <th>Provider</th>
                  <th>Status</th>
                  <th>Attempts</th>
                  <th>Issue</th>
                  <th>Error / Action</th>
                </tr>
              </thead>
              <tbody>
                {executions.map((ex) => (
                  <tr key={ex.id}>
                    <td>
                      <strong>#{ex.task_id}</strong> {ex.task_title || ""}
                    </td>
                    <td>
                      {ex.provider}
                      {ex.is_mock ? " (mock)" : ""}
                    </td>
                    <td>
                      <span className={`flag-badge exec-${ex.status}`}>
                        {ex.status}
                      </span>
                    </td>
                    <td>
                      {ex.attempt_count}/{ex.max_attempts}
                    </td>
                    <td>
                      {ex.external_issue_url ? (
                        <a
                          href={ex.external_issue_url}
                          target="_blank"
                          rel="noreferrer"
                          className="source-link"
                        >
                          {ex.external_issue_key}{" "}
                          <ExternalLink size={11} style={{ verticalAlign: "middle" }} />
                        </a>
                      ) : (
                        "—"
                      )}
                    </td>
                    <td>
                      {ex.status === "failed" ? (
                        <div className="flag-row">
                          <span className="muted-text">{ex.last_error?.slice(0, 90)}</span>
                          <button
                            className="secondary-btn small-btn"
                            disabled={retryingId === ex.id}
                            onClick={() => handleRetry(ex.id)}
                          >
                            <RefreshCw size={12} /> Retry
                          </button>
                        </div>
                      ) : (
                        <span className="muted-text">
                          key: {ex.idempotency_key.slice(0, 10)}…
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

export default Executions;
