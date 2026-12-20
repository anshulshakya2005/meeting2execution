import { useEffect, useState } from "react";
import { Upload, FileText, LoaderCircle } from "lucide-react";
import {
  uploadMeeting,
  analyzeMeeting,
  getProjects,
  type Project,
} from "../services/api";

interface Props {
  onUploaded: (meetingId: number) => void;
}

function MeetingUpload({ onUploaded }: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getProjects()
      .then((list) => {
        setProjects(list);
        if (list.length > 0) {
          setSelectedProjectId(String(list[0].id));
        }
      })
      .catch(() => {
        // Fallback: upload endpoint assigns Default Project automatically
      });
  }, []);

  const handleUpload = async () => {
    if (!file) {
      setError("Please select a transcript file.");
      return;
    }

    setLoading(true);
    setError("");

    try {
      const projectId = selectedProjectId ? Number(selectedProjectId) : undefined;
      const uploaded = await uploadMeeting(file, projectId);
      await analyzeMeeting(uploaded.meeting_id);
      onUploaded(uploaded.meeting_id);
    } catch (err: any) {
      setError(
        err.response?.data?.detail || "Upload or analysis failed."
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="content-card upload-card">
      <div className="upload-icon">
        <Upload size={30} />
      </div>

      <h2>Upload Meeting Transcript</h2>
      <p>
        Upload your transcript into a project to extract context-aware tasks,
        decisions, duplicates, and ambiguities.
      </p>

      {projects.length > 0 && (
        <div className="form-row-center">
          <label htmlFor="project-select">Project</label>
          <select
            id="project-select"
            className="select-input"
            value={selectedProjectId}
            onChange={(e) => setSelectedProjectId(e.target.value)}
          >
            {projects.map((project) => (
              <option key={project.id} value={project.id}>
                {project.name} ({project.meetings_count} meetings)
              </option>
            ))}
          </select>
        </div>
      )}

      <label className="file-drop">
        <FileText size={28} />
        <strong>
          {file ? file.name : "Choose your transcript"}
        </strong>
        <span>TXT or MD files, maximum 5 MB</span>

        <input
          type="file"
          accept=".txt,.md"
          hidden
          onChange={(e) => setFile(e.target.files?.[0] || null)}
        />
      </label>

      {error && <p className="error-text">{error}</p>}

      <button
        className="primary-btn"
        onClick={handleUpload}
        disabled={loading || !file}
      >
        {loading ? (
          <>
            <LoaderCircle className="spin" size={18} />
            Analyzing with Project Memory...
          </>
        ) : (
          "Upload and Analyze"
        )}
      </button>
    </div>
  );
}

export default MeetingUpload;
