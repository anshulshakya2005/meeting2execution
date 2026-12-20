import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  CalendarDays,
  CheckCircle2,
  Copy,
  ListChecks,
  Plus,
  Search,
} from "lucide-react";

import { getMeetings } from "../services/api";

function Meetings() {
  const [meetings, setMeetings] = useState<any[]>([]);
  const [query, setQuery] = useState("");
  const [projectFilter, setProjectFilter] = useState<string>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    getMeetings()
      .then((data) => setMeetings(data))
      .catch(() => setError("Could not load meetings."))
      .finally(() => setLoading(false));
  }, []);

  const projectNames = useMemo(() => {
    const names = new Set<string>();
    meetings.forEach((m) => {
      if (m.project_name) names.add(m.project_name);
    });
    return Array.from(names).sort();
  }, [meetings]);

  const filteredMeetings = useMemo(() => {
    const q = query.trim().toLowerCase();
    return meetings.filter((m) => {
      if (projectFilter !== "all" && (m.project_name || "Unassigned") !== projectFilter) {
        return false;
      }
      if (!q) return true;
      return (
        (m.title || "").toLowerCase().includes(q) ||
        (m.summary || "").toLowerCase().includes(q) ||
        (m.project_name || "").toLowerCase().includes(q)
      );
    });
  }, [meetings, query, projectFilter]);

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="eyebrow">MEETING ARCHIVE</p>
          <h1>All Meetings</h1>
          <p>
            Browse, search, and review every analyzed meeting across your
            projects.
          </p>
        </div>

        <Link to="/upload" className="primary-btn">
          <Plus size={16} /> Upload Meeting
        </Link>
      </div>

      {error && <p className="error-text">{error}</p>}

      <div className="content-card">
        <div className="meetings-toolbar">
          <div className="search-input-wrap">
            <Search size={16} className="search-icon" />
            <input
              className="text-input search-with-icon"
              type="text"
              placeholder="Search meetings by title, summary, or project..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>

          <div className="project-chips">
            <button
              type="button"
              className={`chip-btn small ${projectFilter === "all" ? "active" : ""}`}
              onClick={() => setProjectFilter("all")}
            >
              All Projects
              <span className="chip-count">{meetings.length}</span>
            </button>
            {projectNames.map((name) => (
              <button
                key={name}
                type="button"
                className={`chip-btn small ${projectFilter === name ? "active" : ""}`}
                onClick={() => setProjectFilter(name)}
              >
                {name}
                <span className="chip-count">
                  {meetings.filter((m) => m.project_name === name).length}
                </span>
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="content-card repo-list-card">
        <div className="repo-list-header">
          <span className="muted-text">
            Showing <strong className="text-bright">{filteredMeetings.length}</strong>{" "}
            of {meetings.length} meeting{meetings.length === 1 ? "" : "s"}
          </span>
        </div>

        {loading ? (
          <div className="empty-state">
            <p className="muted-text">Loading meetings...</p>
          </div>
        ) : filteredMeetings.length === 0 ? (
          <div className="empty-state">
            <CalendarDays size={28} />
            <h3>No meetings match</h3>
            <p className="muted-text">
              {meetings.length === 0
                ? "Upload your first transcript to start extracting tasks and decisions."
                : "Try clearing your search or choosing a different project."}
            </p>
            {meetings.length === 0 && (
              <Link to="/upload" className="primary-btn small-btn">
                <Plus size={14} /> Upload Meeting
              </Link>
            )}
          </div>
        ) : (
          filteredMeetings.map((meeting) => {
            const taskCount = meeting.tasks?.length || 0;
            const decisionCount = meeting.decisions?.length || 0;
            const dupCount =
              meeting.tasks?.filter((t: any) => t.is_possible_duplicate).length || 0;
            const ambCount =
              meeting.tasks?.filter((t: any) => t.is_ambiguous).length || 0;
            const formattedDate = meeting.created_at
              ? new Date(meeting.created_at).toLocaleDateString(undefined, {
                  year: "numeric",
                  month: "short",
                  day: "numeric",
                })
              : "Recently uploaded";

            return (
              <Link
                key={meeting.id}
                to={`/meetings/${meeting.id}`}
                className="meeting-row meeting-list-row"
              >
                <div className="meeting-row-main">
                  <div className="meeting-row-title">
                    <strong>{meeting.title}</strong>
                    <span className="id-tag">#{meeting.id}</span>
                    {meeting.project_name && (
                      <span className="flag-badge decision-ref">
                        {meeting.project_name}
                      </span>
                    )}
                  </div>

                  {meeting.summary && (
                    <p className="meeting-row-summary">
                      {meeting.summary.slice(0, 150)}
                      {meeting.summary.length > 150 ? "…" : ""}
                    </p>
                  )}

                  <div className="meeting-row-meta">
                    <span>
                      <CalendarDays size={13} /> {formattedDate}
                    </span>
                    <span>
                      <ListChecks size={13} /> {taskCount} task
                      {taskCount === 1 ? "" : "s"}
                    </span>
                    <span>
                      <CheckCircle2 size={13} /> {decisionCount} decision
                      {decisionCount === 1 ? "" : "s"}
                    </span>
                    {dupCount > 0 && (
                      <span className="meta-warn">
                        <Copy size={12} /> {dupCount} dup
                      </span>
                    )}
                    {ambCount > 0 && (
                      <span className="meta-danger">
                        <AlertTriangle size={12} /> {ambCount} unclear
                      </span>
                    )}
                  </div>
                </div>

                <span className="meeting-row-action">
                  Open <ArrowRight size={14} />
                </span>
              </Link>
            );
          })
        )}
      </div>
    </div>
  );
}

export default Meetings;
