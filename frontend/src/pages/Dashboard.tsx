import { useEffect, useState } from "react";
import {
  ArrowRight,
  CalendarDays,
  CheckCircle,
  Clock,
  ListChecks,
  UploadCloud,
} from "lucide-react";
import { Link } from "react-router-dom";

import OrbitalEmblem from "../components/OrbitalEmblem";
import SummaryCard from "../components/SummaryCard";
import { getMeetings } from "../services/api";

function Dashboard() {
  const [meetings, setMeetings] = useState<any[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    getMeetings()
      .then(setMeetings)
      .catch(() => setError("Could not load meetings."));
  }, []);

  const tasks = meetings.flatMap((m) => m.tasks || []);
  const decisions = meetings.flatMap((m) => m.decisions || []);

  const pending = tasks.filter(
    (task) => task.status === "pending_review"
  ).length;

  return (
    <div className="page">
      <div className="hero-banner">
        <div className="hero-banner-content">
          <p className="eyebrow">COMMAND CENTER</p>
          <h1>Meeting2Execution</h1>
          <p>
            Convert conversations into grounded, deduplicated, dependency-ordered
            GitHub &amp; Jira executions.
          </p>
          <div className="action-buttons">
            <Link to="/upload" className="primary-btn">
              <UploadCloud size={16} /> Upload Meeting
            </Link>
            <Link to="/meetings" className="secondary-btn">
              View All Meetings <ArrowRight size={15} />
            </Link>
          </div>
        </div>

        <OrbitalEmblem
          size="lg"
          showControls
          label="Meeting2Execution animated orbital emblem"
        />
      </div>

      {error && <p className="error-text">{error}</p>}

      <div className="stats-grid">
        <SummaryCard
          title="Total Meetings"
          value={meetings.length}
          icon={CalendarDays}
          description="Meetings indexed in memory"
        />

        <SummaryCard
          title="Extracted Tasks"
          value={tasks.length}
          icon={ListChecks}
          description="Action items identified by AI"
        />

        <SummaryCard
          title="Pending Approvals"
          value={pending}
          icon={Clock}
          description="Waiting for human review"
        />

        <SummaryCard
          title="Decisions"
          value={decisions.length}
          icon={CheckCircle}
          description="Historical decisions tracked"
        />
      </div>

      <div className="content-card">
        <div className="card-row">
          <h2>Recent Meetings</h2>
          <Link to="/meetings" className="source-link">
            View all →
          </Link>
        </div>

        {meetings.length === 0 ? (
          <p className="muted-text">
            No meetings found. Upload your first transcript.
          </p>
        ) : (
          meetings.slice(0, 5).map((meeting) => {
            const formatted = meeting.created_at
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
                className="meeting-row"
              >
                <div>
                  <div className="meeting-row-title">
                    <strong>{meeting.title}</strong>
                    {meeting.project_name && (
                      <span className="flag-badge decision-ref">
                        {meeting.project_name}
                      </span>
                    )}
                  </div>
                  <p>{formatted}</p>
                </div>
                <span className="meeting-row-action">
                  View <ArrowRight size={14} />
                </span>
              </Link>
            );
          })
        )}
      </div>
    </div>
  );
}

export default Dashboard;
