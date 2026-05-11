/**
 * Hali API Client
 * All requests go through this module — never fetch directly from components.
 * Base URL from VITE_API_URL environment variable.
 */

const BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:8000";

async function get(path) {
  const res = await fetch(`${BASE_URL}${path}`);
  if (!res.ok) throw new Error(`API error ${res.status}: ${path}`);
  return res.json();
}

async function post(path, body) {
  const res = await fetch(`${BASE_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`API error ${res.status}: ${path}`);
  return res.json();
}

// ── Engine 1 — Risk ───────────────────────────────────────────────────────────
export const getRiskSegments = () => get("/api/v1/risk/segments");
export const getSegmentDetail = (id) => get(`/api/v1/risk/segments/${id}/detail`);

// ── Engine 2 — Flood ──────────────────────────────────────────────────────────
export const predictFlood = (stationId) =>
  get(`/api/v1/flood/predict?station_id=${stationId}`);
export const getFloodEvents = (activeOnly = false) =>
  get(`/api/v1/flood/events?active_only=${activeOnly}`);

// ── Engine 2 — Blockages ──────────────────────────────────────────────────────
export const getBlockageCandidates = (status = "unverified") =>
  get(`/api/v1/blockages?status=${status}`);
export const verifyBlockage = (id, status, verifiedBy, notes = "") =>
  post(`/api/v1/blockages/${id}/verify?verification_status=${status}&verified_by=${verifiedBy}&notes=${notes}`, {});

// ── Engine 3 — Crossings ──────────────────────────────────────────────────────
export const getCrossings = () => get("/api/v1/crossings");
export const getCrossingDetail = (id) => get(`/api/v1/crossings/${id}`);
export const registerAlert = (phoneNumber, crossingIds, channel = "sms") =>
  post(
    `/api/v1/crossings/register?phone_number=${encodeURIComponent(phoneNumber)}&channel=${channel}`,
    crossingIds.map((id) => ({ crossing_ids: id }))
  );

// ── Infrastructure Planning ───────────────────────────────────────────────────
export const getInfrastructurePriority = (minScore = 0, limit = 50) =>
  get(`/api/v1/infrastructure/priority?min_score=${minScore}&limit=${limit}`);

// ── Decision Log ──────────────────────────────────────────────────────────────
export const logDecision = (payload) => {
  const params = new URLSearchParams(payload).toString();
  return post(`/api/v1/decisions?${params}`, {});
};
export const getDecisions = () => get("/api/v1/decisions");

// ── Alerts ────────────────────────────────────────────────────────────────────
export const getAlertLog = () => get("/api/v1/alerts/log");

// ── Health ────────────────────────────────────────────────────────────────────
export const checkHealth = () => get("/health");
