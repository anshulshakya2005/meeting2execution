import axios from "axios";

const API_BASE_URL =
  import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

const TOKEN_STORAGE_KEY = "m2e_access_token";

export const getStoredToken = () => localStorage.getItem(TOKEN_STORAGE_KEY);
export const setStoredToken = (token: string) =>
  localStorage.setItem(TOKEN_STORAGE_KEY, token);
export const clearStoredToken = () =>
  localStorage.removeItem(TOKEN_STORAGE_KEY);

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    "Content-Type": "application/json",
  },
});

api.interceptors.request.use((config) => {
  const token = getStoredToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401 && getStoredToken()) {
      clearStoredToken();
      window.dispatchEvent(new Event("m2e-auth-expired"));
    }
    return Promise.reject(error);
  }
);

export interface User {
  id: number;
  email: string;
  full_name: string;
  role: "admin" | "reviewer" | "member";
  is_active: boolean;
  created_at?: string | null;
}

export interface PullRequest {
  id: number;
  task_id: number;
  task_title?: string | null;
  project_id?: number | null;
  provider: string;
  pr_number: number;
  title: string;
  url: string;
  branch?: string | null;
  author?: string | null;
  state: "open" | "merged" | "closed";
  is_draft: boolean;
  linked_issue_number?: number | null;
  is_mock: boolean;
  merged_at?: string | null;
  last_synced_at?: string | null;
}

export interface VectorBackendInfo {
  mode: "pgvector" | "numpy_fallback";
  pgvector_installed: boolean;
  dimension: number;
  model: string;
}

export interface Project {
  id: number;
  name: string;
  description?: string | null;
  created_at?: string;
  updated_at?: string;
  meetings_count: number;
  decisions_count: number;
  tasks_count: number;
}

export interface ProjectMemory {
  project_id: number;
  project_name: string;
  meetings_count: number;
  decisions_count: number;
  tasks_count: number;
  chunks_count: number;
  embedded_tasks_count: number;
  duplicate_tasks_count: number;
  ambiguous_tasks_count: number;
  tasks_with_acceptance_criteria: number;
  vector_backend: VectorBackendInfo;
}

export interface SearchResult {
  source_type: "transcript" | "decision" | "task";
  source_id: number;
  meeting_id: number;
  meeting_title: string;
  text: string;
  metadata?: Record<string, any>;
  created_at?: string | null;
  similarity: number;
}

export interface HistoricalDecision {
  id: number;
  meeting_id: number;
  meeting_title: string;
  decision_text: string;
  evidence?: string | null;
  confidence?: number | null;
  created_at?: string | null;
  similarity?: number | null;
}

export interface Meeting {
  id: number;
  project_id?: number | null;
  project_name?: string | null;
  title: string;
  transcript: string;
  summary?: string;
  created_at?: string;
}

export interface DependencyRef {
  task_id: number;
  title: string;
  status: string;
  reason?: string | null;
}

export interface TaskExecution {
  id: number;
  task_id: number;
  task_title?: string | null;
  project_id?: number | null;
  provider: "github" | "jira";
  idempotency_key: string;
  status: "pending" | "in_progress" | "succeeded" | "failed";
  is_mock: boolean;
  attempt_count: number;
  max_attempts: number;
  http_status?: number | null;
  last_error?: string | null;
  next_retry_at?: string | null;
  external_issue_id?: string | null;
  external_issue_key?: string | null;
  external_issue_url?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface IntegrationConfig {
  id: number;
  project_id: number;
  provider: "github" | "jira";
  enabled: boolean;
  mock_mode: boolean;
  has_credentials_in_env: boolean;
  github_owner?: string | null;
  github_repo?: string | null;
  github_labels: string[];
  jira_base_url?: string | null;
  jira_project_key?: string | null;
  jira_issue_type?: string | null;
  jira_labels: string[];
  updated_at?: string | null;
}

export interface DependencyGraphNode {
  task_id: number;
  meeting_id: number;
  title: string;
  status: string;
  assignee?: string | null;
  readiness: "ready" | "blocked" | "completed" | "synced" | "rejected";
  layer: number;
  blocker_ids: number[];
  unmet_blocker_ids: number[];
  synced: Array<{
    provider: string;
    external_issue_key?: string | null;
    external_issue_url?: string | null;
    is_mock: boolean;
  }>;
}

export interface DependencyGraphEdge {
  id: number;
  task_id: number;
  depends_on_task_id: number;
  reason?: string | null;
}

export interface DependencyGraph {
  project_id: number;
  nodes: DependencyGraphNode[];
  edges: DependencyGraphEdge[];
  execution_order: number[];
  has_cycle: boolean;
  cycle_nodes: number[];
}

export interface Task {
  id: number;
  project_id?: number | null;
  meeting_id?: number;
  title: string;
  description?: string;
  assignee?: string;
  deadline?: string;
  acceptance_criteria?: string[];
  acceptance_criteria_context?: string | null;
  evidence?: string;
  confidence?: number | null;
  status: string;
  is_possible_duplicate?: boolean;
  duplicate_of_task_id?: number | null;
  duplicate_of_title?: string | null;
  duplicate_similarity?: number | null;
  duplicate_reason?: string | null;
  is_ambiguous?: boolean;
  ambiguity_reasons?: string[];
  clarifying_questions?: string[];
  related_decision_ids?: number[];
  approved_by?: string | null;
  approved_at?: string | null;
  rejected_by?: string | null;
  rejected_at?: string | null;
  rejection_reason?: string | null;
  blocked_by?: DependencyRef[];
  blocks?: DependencyRef[];
  executions?: TaskExecution[];
  pull_requests?: PullRequest[];
}

export interface TaskUpdateData {
  title?: string;
  description?: string;
  assignee?: string;
  deadline?: string | null;
  acceptance_criteria?: string[];
  status?: string;
  is_ambiguous?: boolean;
  is_possible_duplicate?: boolean;
}

export interface Decision {
  id: number;
  meeting_id?: number;
  meeting_title?: string;
  decision_text: string;
  evidence?: string;
  confidence?: number | null;
}

export interface MeetingDetails extends Meeting {
  tasks?: Task[];
  decisions?: Decision[];
  referenced_historical_decisions?: Decision[];
}

// ==========================================
// Projects & Project Intelligence API
// ==========================================

export const getProjects = async (): Promise<Project[]> => {
  const response = await api.get("/api/projects/");
  return response.data;
};

export const createProject = async (data: {
  name: string;
  description?: string;
}): Promise<Project> => {
  const response = await api.post("/api/projects/", data);
  return response.data;
};

export const getProjectMemory = async (
  projectId: number
): Promise<ProjectMemory> => {
  const response = await api.get(`/api/projects/${projectId}/memory`);
  return response.data;
};

export const getProjectDecisions = async (
  projectId: number,
  query?: string
): Promise<{
  project_id: number;
  query: string | null;
  vector_backend: VectorBackendInfo;
  decisions: HistoricalDecision[];
}> => {
  const response = await api.get(`/api/projects/${projectId}/decisions`, {
    params: query && query.trim() ? { q: query.trim() } : undefined,
  });
  return response.data;
};

export const searchProjectMemory = async (
  projectId: number,
  query: string,
  sourceTypes?: Array<"transcript" | "decision" | "task">,
  topK = 8
): Promise<{
  project_id: number;
  query: string;
  vector_backend: VectorBackendInfo;
  count: number;
  results: SearchResult[];
}> => {
  const response = await api.post(`/api/projects/${projectId}/search`, {
    query,
    top_k: topK,
    source_types: sourceTypes && sourceTypes.length ? sourceTypes : null,
  });
  return response.data;
};

export const reindexProjectMemory = async (projectId: number) => {
  const response = await api.post(`/api/projects/${projectId}/reindex`);
  return response.data;
};

// ==========================================
// Meetings API
// ==========================================

export const uploadMeeting = async (file: File, projectId?: number) => {
  const formData = new FormData();
  formData.append("file", file);
  if (projectId !== undefined) {
    formData.append("project_id", String(projectId));
  }

  const response = await api.post("/api/meetings/upload", formData, {
    headers: {
      "Content-Type": "multipart/form-data",
    },
  });

  return response.data;
};

export const analyzeMeeting = async (meetingId: number) => {
  const response = await api.post(`/api/meetings/${meetingId}/analyze`);
  return response.data;
};

export const getMeetings = async (projectId?: number) => {
  const response = await api.get("/api/meetings/", {
    params: projectId !== undefined ? { project_id: projectId } : undefined,
  });
  return response.data;
};

export const getMeeting = async (meetingId: number) => {
  const response = await api.get(`/api/meetings/${meetingId}`);
  return response.data;
};

// ==========================================
// Tasks API
// ==========================================

export const updateTask = async (taskId: number, data: TaskUpdateData) => {
  const response = await api.patch(`/api/tasks/${taskId}`, data);
  return response.data;
};

export const updateTaskStatus = async (taskId: number, status: string) => {
  const response = await api.patch(`/api/tasks/${taskId}`, {
    status,
  });
  return response.data;
};

export const dismissTaskDuplicate = async (taskId: number) => {
  const response = await api.post(`/api/tasks/${taskId}/dismiss-duplicate`);
  return response.data;
};

export const generateTaskAcceptanceCriteria = async (taskId: number) => {
  const response = await api.post(
    `/api/tasks/${taskId}/generate-acceptance-criteria`
  );
  return response.data;
};

// ==========================================
// Week 3: Approvals, Integrations, Execution & DAG
// ==========================================

export const approveTask = async (taskId: number, approvedBy = "reviewer") => {
  const response = await api.post(`/api/tasks/${taskId}/approve`, {
    approved_by: approvedBy,
  });
  return response.data;
};

export const rejectTask = async (
  taskId: number,
  reason?: string,
  rejectedBy = "reviewer"
) => {
  const response = await api.post(`/api/tasks/${taskId}/reject`, {
    rejected_by: rejectedBy,
    reason,
  });
  return response.data;
};

export const approveAllMeetingTasks = async (
  meetingId: number,
  includeFlagged = false,
  approvedBy = "reviewer"
) => {
  const response = await api.post(`/api/meetings/${meetingId}/approve-all`, {
    approved_by: approvedBy,
    include_flagged: includeFlagged,
  });
  return response.data;
};

export const previewTaskExecution = async (
  taskId: number,
  provider: "github" | "jira"
) => {
  const response = await api.get(`/api/tasks/${taskId}/execution-preview`, {
    params: { provider },
  });
  return response.data;
};

export const executeTask = async (
  taskId: number,
  provider: "github" | "jira",
  force = false
) => {
  const response = await api.post(`/api/tasks/${taskId}/execute`, {
    provider,
    force,
  });
  return response.data;
};

export const executeMeetingApproved = async (
  meetingId: number,
  provider: "github" | "jira",
  force = false
) => {
  const response = await api.post(
    `/api/meetings/${meetingId}/execute-approved`,
    { provider, force }
  );
  return response.data;
};

export const getProjectIntegrations = async (
  projectId: number
): Promise<{ project_id: number; integrations: IntegrationConfig[] }> => {
  const response = await api.get(`/api/projects/${projectId}/integrations`);
  return response.data;
};

export const updateProjectIntegration = async (
  projectId: number,
  provider: "github" | "jira",
  data: Partial<IntegrationConfig>
): Promise<IntegrationConfig> => {
  const response = await api.put(
    `/api/projects/${projectId}/integrations/${provider}`,
    data
  );
  return response.data;
};

export const testProjectIntegration = async (
  projectId: number,
  provider: "github" | "jira"
) => {
  const response = await api.post(
    `/api/projects/${projectId}/integrations/${provider}/test`
  );
  return response.data;
};

export const getProjectDependencies = async (
  projectId: number
): Promise<DependencyGraph> => {
  const response = await api.get(`/api/projects/${projectId}/dependencies`);
  return response.data;
};

export const addTaskDependency = async (
  taskId: number,
  dependsOnTaskId: number,
  reason?: string
) => {
  const response = await api.post(`/api/tasks/${taskId}/dependencies`, {
    depends_on_task_id: dependsOnTaskId,
    reason,
  });
  return response.data;
};

export const removeTaskDependency = async (
  taskId: number,
  dependsOnTaskId: number
) => {
  const response = await api.delete(
    `/api/tasks/${taskId}/dependencies/${dependsOnTaskId}`
  );
  return response.data;
};

export const getProjectExecutions = async (
  projectId: number
): Promise<{
  project_id: number;
  count: number;
  executions: TaskExecution[];
}> => {
  const response = await api.get(`/api/projects/${projectId}/executions`);
  return response.data;
};

export const executeProjectApproved = async (
  projectId: number,
  provider: "github" | "jira",
  force = false
) => {
  const response = await api.post(
    `/api/projects/${projectId}/execute-approved`,
    { provider, force }
  );
  return response.data;
};

export const retryExecution = async (executionId: number) => {
  const response = await api.post(`/api/executions/${executionId}/retry`);
  return response.data;
};

// ==========================================
// Week 4: Auth, RBAC & PR Lifecycle
// ==========================================

export const registerUser = async (data: {
  email: string;
  full_name: string;
  password: string;
}): Promise<{ access_token: string; user: User }> => {
  const response = await api.post("/api/auth/register", data);
  return response.data;
};

export const loginUser = async (data: {
  email: string;
  password: string;
}): Promise<{ access_token: string; user: User }> => {
  const response = await api.post("/api/auth/login", data);
  return response.data;
};

export const getCurrentUser = async (): Promise<{ user: User }> => {
  const response = await api.get("/api/auth/me");
  return response.data;
};

export const getProjectPullRequests = async (
  projectId: number
): Promise<{
  project_id: number;
  count: number;
  pull_requests: PullRequest[];
}> => {
  const response = await api.get(`/api/projects/${projectId}/pull-requests`);
  return response.data;
};

export const syncProjectPullRequests = async (projectId: number) => {
  const response = await api.post(`/api/projects/${projectId}/sync-prs`);
  return response.data;
};

export default api;
