
import { useEffect, useState } from "react";
import { CalendarDays, ListChecks, Clock, CheckCircle } from "lucide-react";
import { Link } from "react-router-dom";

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
      <div className="page-header">
        <div>
          <p className="eyebrow">OVERVIEW</p>
          <h1>Dashboard</h1>
          <p>Here's what's happening with your meetings.</p>
        </div>

        <Link to="/meetings" className="primary-btn">
          + New Meeting
        </Link>
      </div>

      {error && <p className="error-text">{error}</p>}

      <div className="stats-grid">
        <SummaryCard
          title="Total Meetings"
          value={meetings.length}
          icon={CalendarDays}
          description="Meetings uploaded"
        />

        <SummaryCard
          title="Extracted Tasks"
          value={tasks.length}
          icon={ListChecks}
          description="Tasks identified by AI"
        />

        <SummaryCard
          title="Pending Approvals"
          value={pending}
          icon={Clock}
          description="Waiting for your review"
        />

        <SummaryCard
          title="Decisions"
          value={decisions.length}
          icon={CheckCircle}
          description="Decisions extracted"
        />
      </div>

      <div className="content-card">
        <div className="card-row">
          <h2>Recent Meetings</h2>
          <Link to="/meetings">View all</Link>
        </div>

        {meetings.length === 0 ? (
          <p>No meetings found. Upload your first transcript.</p>
        ) : (
          meetings.slice(0, 5).map((meeting) => (
            <Link
              key={meeting.id}
              to={`/meetings/${meeting.id}`}
              className="meeting-row"
            >
              <div>
                <strong>{meeting.title}</strong>
                <p>{meeting.created_at || "Recently uploaded"}</p>
              </div>
              <span>View →</span>
            </Link>
          ))
        )}
      </div>
    </div>
  );
}

export default Dashboard;
