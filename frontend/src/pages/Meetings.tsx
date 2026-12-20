
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import MeetingUpload from "../components/MeetingUpload";
import { getMeetings } from "../services/api";

function Meetings() {
  const [meetings, setMeetings] = useState<any[]>([]);
  const navigate = useNavigate();

  const loadMeetings = () => {
    getMeetings()
      .then(setMeetings)
      .catch(console.error);
  };

  useEffect(() => {
    loadMeetings();
  }, []);

  const handleUploaded = (meetingId: number) => {
    navigate(`/meetings/${meetingId}`);
  };

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <p className="eyebrow">WORKSPACE</p>
          <h1>Meetings</h1>
          <p>Upload and manage your meeting transcripts.</p>
        </div>
      </div>

      <MeetingUpload onUploaded={handleUploaded} />

      <h2 className="section-title">All Meetings</h2>

      <div className="content-card">
        {meetings.length === 0 ? (
          <p>No meetings uploaded yet.</p>
        ) : (
          meetings.map((meeting) => (
            <Link
              key={meeting.id}
              to={`/meetings/${meeting.id}`}
              className="meeting-row"
            >
              <div>
                <strong>{meeting.title}</strong>
                <p>Meeting ID: {meeting.id}</p>
              </div>
              <span>View details →</span>
            </Link>
          ))
        )}
      </div>
    </div>
  );
}

export default Meetings;
