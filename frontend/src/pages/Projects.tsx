import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Search,
  RefreshCw,
  FolderPlus,
  Database,
  GitBranch,
  Copy,
  AlertTriangle,
  Layers,
  LoaderCircle,
} from "lucide-react";

import {
  getProjects,
  createProject,
  getProjectMemory,
  getProjectDecisions,
  searchProjectMemory,
  reindexProjectMemory,
  type Project,
  type ProjectMemory,
  type SearchResult,
  type HistoricalDecision,
} from "../services/api";

type SourceFilter = "transcript" | "decision" | "task";

function Projects() {
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [memory, setMemory] = useState<ProjectMemory | null>(null);
  const [decisions, setDecisions] = useState<HistoricalDecision[]>([]);

  // Create project form
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [creating, setCreating] = useState(false);

  // Semantic search
  const [query, setQuery] = useState("");
  const [sourceFilters, setSourceFilters] = useState<SourceFilter[]>([]);
  const [searchResults, setSearchResults] = useState<SearchResult[] | null>(null);
  const [searching, setSearching] = useState(false);

  // Historical decision query
  const [decisionQuery, setDecisionQuery] = useState("");
  const [reindexing, setReindexing] = useState(false);
  const [statusMessage, setStatusMessage] = useState("");
  const [error, setError] = useState("");

  const loadProjects = async (keepId?: number) => {
    try {
      const list = await getProjects();
      setProjects(list);
      const targetId =
        keepId ?? selectedId ?? (list.length > 0 ? list[0].id : null);
      if (targetId !== null) {
        setSelectedId(targetId);
      }
    } catch {
      setError("Failed to load projects.");
    }
  };

  const loadProjectDetails = async (projectId: number) => {
    try {
      setError("");
      const [mem, dec] = await Promise.all([
        getProjectMemory(projectId),
        getProjectDecisions(projectId),
      ]);
      setMemory(mem);
      setDecisions(dec.decisions);
    } catch {
      setError("Failed to load project memory.");
    }
  };

  useEffect(() => {
    loadProjects();
  }, []);

  useEffect(() => {
    if (selectedId !== null) {
      setSearchResults(null);
      setDecisionQuery("");
      loadProjectDetails(selectedId);
    }
  }, [selectedId]);

  const handleCreateProject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) return;
    try {
      setCreating(true);
      setError("");
      const created = await createProject({
        name: newName.trim(),
        description: newDesc.trim() || undefined,
      });
      setNewName("");
      setNewDesc("");
      await loadProjects(created.id);
      setStatusMessage(`Created project "${created.name}".`);
    } catch (err: any) {
      setError(err.response?.data?.detail || "Could not create project.");
    } finally {
      setCreating(false);
    }
  };

  const toggleSource = (source: SourceFilter) => {
    setSourceFilters((prev) =>
      prev.includes(source)
        ? prev.filter((item) => item !== source)
        : [...prev, source]
    );
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId || !query.trim()) return;
    try {
      setSearching(true);
      setError("");
      const data = await searchProjectMemory(
        selectedId,
        query.trim(),
        sourceFilters.length ? sourceFilters : undefined,
        10
      );
      setSearchResults(data.results);
    } catch (err: any) {
      setError(err.response?.data?.detail || "Semantic search failed.");
    } finally {
      setSearching(false);
    }
  };

  const handleDecisionFilter = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedId) return;
    try {
      setError("");
      const data = await getProjectDecisions(selectedId, decisionQuery);
      setDecisions(data.decisions);
    } catch {
      setError("Could not retrieve historical decisions.");
    }
  };

  const handleReindex = async () => {
    if (!selectedId) return;
    try {
      setReindexing(true);
      setError("");
      const stats = await reindexProjectMemory(selectedId);
      setStatusMessage(
        `Indexed ${stats.meetings_indexed} meetings, ${stats.chunks_indexed} chunks, ${stats.decisions_indexed} decisions, and ${stats.tasks_indexed} tasks.`
      );
      await loadProjectDetails(selectedId);
    } catch {
      setError("Failed to re-index project memory.");
    } finally {
      setReindexing(false);
    }
  };

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="eyebrow">WEEK 2 · PROJECT INTELLIGENCE</p>
          <h1>Project Memory</h1>
          <p>
            Search across meetings, retrieve historical decisions, and track
            duplicates and ambiguities per project.
          </p>
        </div>

        {memory && (
          <button
            className="secondary-btn"
            onClick={handleReindex}
            disabled={reindexing}
          >
            {reindexing ? (
              <>
                <LoaderCircle className="spin" size={16} /> Indexing...
              </>
            ) : (
              <>
                <RefreshCw size={16} /> Re-index Embeddings
              </>
            )}
          </button>
        )}
      </div>

      {error && <p className="error-text">{error}</p>}
      {statusMessage && <p className="success-text">{statusMessage}</p>}

      <div className="content-card">
        <div className="card-row">
          <h2>Projects</h2>
        </div>

        <div className="project-chips">
          {projects.map((p) => (
            <button
              key={p.id}
              className={`chip-btn ${selectedId === p.id ? "active" : ""}`}
              onClick={() => setSelectedId(p.id)}
            >
              {p.name}
              <span className="chip-count">{p.meetings_count}</span>
            </button>
          ))}
        </div>

        <form className="inline-form" onSubmit={handleCreateProject}>
          <input
            className="text-input"
            type="text"
            placeholder="New project name (e.g. Mobile App)"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
          />
          <input
            className="text-input"
            type="text"
            placeholder="Short description (optional)"
            value={newDesc}
            onChange={(e) => setNewDesc(e.target.value)}
          />
          <button
            className="primary-btn"
            type="submit"
            disabled={creating || !newName.trim()}
          >
            <FolderPlus size={16} /> Create Project
          </button>
        </form>
      </div>

      {memory && (
        <>
          <div className="stats-grid">
            <div className="summary-card">
              <div className="summary-top">
                <span>Vector Backend</span>
                <Database size={18} />
              </div>
              <h2 className="compact-stat">
                {memory.vector_backend.mode === "pgvector"
                  ? "pgvector"
                  : "NumPy Fallback"}
              </h2>
              <p>
                {memory.vector_backend.dimension}d · {memory.vector_backend.model}
              </p>
            </div>

            <div className="summary-card">
              <div className="summary-top">
                <span>Indexed Chunks</span>
                <Layers size={18} />
              </div>
              <h2>{memory.chunks_count}</h2>
              <p>{memory.meetings_count} meetings in memory</p>
            </div>

            <div className="summary-card">
              <div className="summary-top">
                <span>Possible Duplicates</span>
                <Copy size={18} />
              </div>
              <h2>{memory.duplicate_tasks_count}</h2>
              <p>Across {memory.tasks_count} tasks</p>
            </div>

            <div className="summary-card">
              <div className="summary-top">
                <span>Needs Clarification</span>
                <AlertTriangle size={18} />
              </div>
              <h2>{memory.ambiguous_tasks_count}</h2>
              <p>
                {memory.tasks_with_acceptance_criteria}/{memory.tasks_count} have
                criteria
              </p>
            </div>
          </div>

          <div className="content-card">
            <h2>
              <Search size={18} /> Semantic Search
            </h2>
            <form className="search-form" onSubmit={handleSearch}>
              <input
                className="text-input"
                type="text"
                placeholder="Ask anything about past meetings, decisions, or tasks (e.g. 'authentication database choice')..."
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              <button
                className="primary-btn"
                type="submit"
                disabled={searching || !query.trim()}
              >
                {searching ? (
                  <LoaderCircle className="spin" size={16} />
                ) : (
                  <Search size={16} />
                )}
                Search
              </button>
            </form>

            <div className="filter-row">
              <span className="muted-text">Filter:</span>
              {(["transcript", "decision", "task"] as SourceFilter[]).map(
                (src) => (
                  <button
                    key={src}
                    type="button"
                    className={`chip-btn small ${
                      sourceFilters.includes(src) ? "active" : ""
                    }`}
                    onClick={() => toggleSource(src)}
                  >
                    {src}
                  </button>
                )
              )}
            </div>

            {searchResults !== null && (
              <div className="search-results">
                {searchResults.length === 0 ? (
                  <p className="muted-text">
                    No matching items found. Try re-indexing embeddings if you
                    have older meetings.
                  </p>
                ) : (
                  searchResults.map((item) => (
                    <div
                      key={`${item.source_type}-${item.source_id}`}
                      className="search-result-card"
                    >
                      <div className="card-row">
                        <div className="flag-row">
                          <span className={`flag-badge src-${item.source_type}`}>
                            {item.source_type}
                          </span>
                          <Link
                            to={`/meetings/${item.meeting_id}`}
                            className="source-link"
                          >
                            {item.meeting_title}
                          </Link>
                        </div>
                        <span className="sim-pill">
                          {Math.round(item.similarity * 100)}% match
                        </span>
                      </div>
                      <p>{item.text}</p>
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          <div className="content-card">
            <div className="card-row">
              <h2>
                <GitBranch size={18} /> Historical Decisions ({decisions.length})
              </h2>
            </div>

            <form className="search-form" onSubmit={handleDecisionFilter}>
              <input
                className="text-input"
                type="text"
                placeholder="Semantically rank decisions (leave empty to show all)..."
                value={decisionQuery}
                onChange={(e) => setDecisionQuery(e.target.value)}
              />
              <button className="secondary-btn" type="submit">
                Filter
              </button>
            </form>

            {decisions.length === 0 ? (
              <p className="muted-text">
                No decisions recorded in this project yet.
              </p>
            ) : (
              <div className="ref-decision-list">
                {decisions.map((d) => (
                  <div key={d.id} className="ref-decision-item">
                    <div className="card-row">
                      <div className="flag-row">
                        <span className="flag-badge decision-ref">
                          Decision #{d.id}
                        </span>
                        <Link
                          to={`/meetings/${d.meeting_id}`}
                          className="source-link"
                        >
                          {d.meeting_title}
                        </Link>
                      </div>
                      {d.similarity != null && (
                        <span className="sim-pill">
                          {Math.round(d.similarity * 100)}% match
                        </span>
                      )}
                    </div>
                    <p>
                      <strong>{d.decision_text}</strong>
                    </p>
                    {d.evidence && <blockquote>{d.evidence}</blockquote>}
                  </div>
                ))}
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}

export default Projects;
