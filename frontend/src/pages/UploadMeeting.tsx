import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, GitBranch, ListChecks, ShieldCheck } from "lucide-react";

import MeetingUpload from "../components/MeetingUpload";
import OrbitalEmblem from "../components/OrbitalEmblem";

function UploadMeeting() {
  const navigate = useNavigate();

  const handleUploaded = (meetingId: number) => {
    navigate(`/meetings/${meetingId}`);
  };

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="eyebrow">INGESTION PIPELINE</p>
          <h1>Upload Meeting</h1>
          <p>
            Turn a raw transcript into structured tasks, decisions, duplicate
            alerts, and dependency links.
          </p>
        </div>

        <Link to="/meetings" className="secondary-btn">
          <ArrowLeft size={16} /> All Meetings
        </Link>
      </div>

      <div className="upload-hero-banner">
        <OrbitalEmblem
          size="md"
          showControls
          label="Animated orbital emblem for meeting ingestion"
        />
        <div className="upload-hero-copy">
          <h2>Contextual Intelligence Ready</h2>
          <p>
            Every uploaded transcript is automatically grounded against your
            project&apos;s past decisions, tasks, and vector memory.
          </p>
          <div className="hero-pill-row">
            <span className="flag-badge decision-ref">
              <GitBranch size={12} /> Historical decision recall
            </span>
            <span className="flag-badge src-decision">
              <ListChecks size={12} /> Testable acceptance criteria
            </span>
            <span className="flag-badge src-transcript">
              <ShieldCheck size={12} /> Human approval gate
            </span>
          </div>
        </div>
      </div>

      <MeetingUpload onUploaded={handleUploaded} />
    </div>
  );
}

export default UploadMeeting;
