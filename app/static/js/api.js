// Thin API client for the ModelDriftWatch backend (error-envelope aware).

export function getApiKey() {
  return localStorage.getItem("driftwatch_api_key") || "";
}
export function setApiKey(key) {
  if (key) localStorage.setItem("driftwatch_api_key", key);
  else localStorage.removeItem("driftwatch_api_key");
}

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  const key = getApiKey();
  if (key && options.method && options.method !== "GET") headers["X-API-Key"] = key;
  const resp = await fetch(path, { ...options, headers });
  const text = await resp.text();
  let body = null;
  try { body = JSON.parse(text); } catch { body = text; }
  if (!resp.ok) {
    const message = body?.error?.message || body?.detail || `Request failed (${resp.status})`;
    const err = new Error(message);
    err.status = resp.status;
    err.body = body;
    throw err;
  }
  return body;
}

function formData(fields) {
  const fd = new FormData();
  for (const [k, v] of Object.entries(fields)) {
    if (v !== undefined && v !== null && v !== "") fd.append(k, v);
  }
  return fd;
}

export const api = {
  get: (path) => request(path),
  postJson: (path, payload) =>
    request(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) }),
  postForm: (path, fields) => request(path, { method: "POST", body: formData(fields) }),

  listProjects: () => request("/api/v1/projects?limit=100"),
  createProject: (payload) => api.postJson("/api/v1/projects", payload),
  listModels: (pid) => request(`/api/v1/projects/${pid}/models`),
  createModel: (pid, fields) => api.postForm(`/api/v1/projects/${pid}/models`, fields),
  uploadReference: (pid, file, extra = {}) =>
    api.postForm(`/api/v1/projects/${pid}/reference`, { file, ...extra }),
  getReference: (pid) => request(`/api/v1/projects/${pid}/reference`),
  uploadBatch: (pid, file) => api.postForm(`/api/v1/projects/${pid}/batches`, { file }),
  listBatches: (pid) => request(`/api/v1/projects/${pid}/batches?limit=100`),
  driftRuns: (pid) => request(`/api/v1/projects/${pid}/drift/runs?limit=100`),
  driftRun: (runId) => request(`/api/v1/drift/runs/${runId}`),
  featureDistribution: (runId, feature) =>
    request(`/api/v1/drift/runs/${runId}/features/${encodeURIComponent(feature)}`),
  latestRecommendation: (pid) => request(`/api/v1/projects/${pid}/recommendation/latest`),
  evaluateRecommendation: (pid) => api.postJson(`/api/v1/projects/${pid}/recommendation/evaluate`, {}),
  alerts: (pid) => request(`/api/v1/projects/${pid}/alerts?limit=100`),
  acknowledgeAlert: (pid, alertId) => api.postJson(`/api/v1/projects/${pid}/alerts/${alertId}/acknowledge`, {}),
  performanceSnapshots: (pid) => request(`/api/v1/projects/${pid}/performance?limit=100`),
  performanceComparison: (pid) => request(`/api/v1/projects/${pid}/performance/comparison`),
  submitLabels: (pid, batchId, file) =>
    api.postForm(`/api/v1/projects/${pid}/performance/labels`, { batch_id: String(batchId), file }),
  runChallengers: (pid, windowRows = 2000) =>
    api.postJson(`/api/v1/projects/${pid}/challengers/run`, { window_rows: windowRows }),
  challengers: (pid) => request(`/api/v1/projects/${pid}/challengers?limit=100`),
  promoteChallenger: (pid, snapshotId) =>
    api.postJson(`/api/v1/projects/${pid}/challengers/${snapshotId}/promote`, {}),
  streamStatus: (pid) => request(`/api/v1/projects/${pid}/stream/status`),
  streamHistory: (pid) => request(`/api/v1/projects/${pid}/stream/events/history?limit=500`),
  streamSeries: (pid) => request(`/api/v1/projects/${pid}/stream/series`),
  startStream: (pid, payload) => api.postJson(`/api/v1/projects/${pid}/stream/start`, payload),
  pauseStream: (pid) => api.postJson(`/api/v1/projects/${pid}/stream/pause`, {}),
  resumeStream: (pid) => api.postJson(`/api/v1/projects/${pid}/stream/resume`, {}),
  stopStream: (pid) => api.postJson(`/api/v1/projects/${pid}/stream/stop`, {}),
  simulate: (pid, payload) => api.postJson(`/api/v1/projects/${pid}/simulate`, payload),
  benchmarkResults: () => request("/api/v1/benchmarks/results"),
  listReports: (pid) => request(`/api/v1/projects/${pid}/reports?limit=100`),
  createReport: (pid, driftRunId = null) =>
    api.postJson(`/api/v1/projects/${pid}/reports`, driftRunId ? { drift_run_id: driftRunId } : {}),
};
