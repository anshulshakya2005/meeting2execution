import { useState } from "react";
import { Upload, FileText, LoaderCircle, CheckCircle2 } from "lucide-react";
import { useEffect } from "react";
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
  const [stage, setStage] = useState<"idle" | "uploading" | "analyzing">("idle");
  const [dragActive, setDragActive] = useState(false);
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

    setError("");
    try {
      setStage("uploading");
      const projectId = selectedProjectId ? Number(selectedProjectId) : undefined;
      const uploaded = await uploadMeeting(file, projectId);

      setStage("analyzing");
      await analyzeMeeting(uploaded.meeting_id);

      onUploaded(uploaded.meeting_id);
    } catch (err: any) {
      setError(
        err.response?.data?.detail || "Upload or analysis failed."
      );
      setStage("idle");
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragActive(false);
    const dropped = e.dataTransfer.files?.[0];
    if (dropped) setFile(dropped);
  };

  const loading = stage !== "idle";

  return (
    <div className="content-card upload-card">
      <div className="upload-icon">
        <Upload size={26} />
      </div>

      <h2>Upload Meeting Transcript</h2>
      <p className="muted-text">
        Drop a transcript into a project to extract grounded tasks, historical
        decisions, duplicates, ambiguities, and DAG dependencies.
      </p>

      {projects.length > 0 && (
        <div className="form-row-center">
          <label htmlFor="project-select">Target Project</label>
          <select
            id="project-select"
            className="select-input"
            value={selectedProjectId}
            onChange={(e) => setSelectedProjectId(e.target.value)}
            disabled={loading}
          >
            {projects.map((project) => (
              <option key={project.id} value={project.id}>
                {project.name} ({project.meetings_count} meetings)
              </option>
            ))}
          </select>
        </div>
      )}

      <label
        className={`file-drop ${dragActive ? "drag-active" : ""} ${file ? "has-file" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragActive(true);
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={handleDrop}
      >
        {file ? (
          <CheckCircle2 size={30} className="file-ready-icon" />
        ) : (
          <FileText size={30} />
        )}
        <strong>{file ? file.name : "Choose or drag your transcript here"}</strong>
        <span>
          {file
            ? `${(file.size / 1024).toFixed(1)} KB · Click to replace`
            : "TXT or MD files · Maximum 5 MB"}
        </span>

        <input
          type="file"
          accept=".txt,.md"
          hidden
          disabled={loading}
          onChange={(e) => setFile(e.target.files?.[0] || null)}
        />
      </label>

      {error && <p className="error-text">{error}</p>}

      {loading && (
        <div className="upload-progress">
          <span className={stage === "uploading" ? "active" : "done"}>
            1. Uploading transcript
          </span>
          <span className={stage === "analyzing" ? "active" : ""}>
            2. Running project-memory AI analysis
          </span>
        </div>
      )}

      <button
        className="primary-btn upload-submit-btn"
        onClick={handleUpload}
        disabled={loading || !file}
      >
        {loading ? (
          <>
            <LoaderCircle className="spin" size={18} />
            {stage === "uploading"
              ? "Uploading transcript..."
              : "Analyzing with Project Memory..."}
          </>
        ) : (
          <>
            <Upload size={16} />
            Upload and Analyze
          </>
        )}
      </button>
    </div>
  );
}

export default MeetingUpload;
