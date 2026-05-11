/**
 * Hali Dashboard — Main App
 *
 * Layout:
 *   Left sidebar  — situation summary, action cards, mode toggle
 *   Main area     — map (realtime mode) or planning panel (planning mode)
 *   Right panel   — crossing detail, decision log, alert log
 *
 * Real-time updates via WebSocket.
 * Offline fallback: last state preserved with data-age banner.
 */

import { useEffect, useState } from "react";
import useStore from "./store/useStore";
import HaliMap from "./components/map/HaliMap";
import SituationPanel from "./components/dashboard/SituationPanel";
import ActionCards from "./components/dashboard/ActionCards";
import PlanningPanel from "./components/planning/PlanningPanel";
import { connectWebSocket, WS_STATUS } from "./services/websocket";
import { getRiskSegments, getCrossings, getBlockageCandidates } from "./services/api";

export default function App() {
  const mode = useStore((s) => s.mode);
  const setMode = useStore((s) => s.setMode);
  const setWsStatus = useStore((s) => s.setWsStatus);
  const setRiskSegments = useStore((s) => s.setRiskSegments);
  const setCrossings = useStore((s) => s.setCrossings);
  const setBlockages = useStore((s) => s.setBlockages);
  const updateSegmentRisk = useStore((s) => s.updateSegmentRisk);
  const updateCrossingStatus = useStore((s) => s.updateCrossingStatus);
  const addAlert = useStore((s) => s.addAlert);
  const recentAlerts = useStore((s) => s.recentAlerts);
  const wsStatus = useStore((s) => s.wsStatus);

  const [selectedCrossingId, setSelectedCrossingId] = useState(null);

  // ── Initial data load ──────────────────────────────────────────────────────
  useEffect(() => {
    Promise.all([
      getRiskSegments().then((data) => setRiskSegments(data.features || [])),
      getCrossings().then((data) => setCrossings(data.features || [])),
      getBlockageCandidates().then((data) => setBlockages(data.features || [])),
    ]).catch((e) => console.error("Initial data load failed", e));
  }, []);

  // ── WebSocket ──────────────────────────────────────────────────────────────
  useEffect(() => {
    connectWebSocket(
      (message) => {
        switch (message.type) {
          case "initial_state":
            // Initial state already loaded via REST — WebSocket supplements
            break;
          case "risk_update":
            updateSegmentRisk(message.segment_id, message.risk_level, message.risk_score);
            break;
          case "crossing_update":
            updateCrossingStatus(message.crossing_id, message.status);
            break;
          case "alert_dispatched":
            addAlert(message);
            break;
          case "heartbeat":
            // Connection is alive — no action needed
            break;
        }
      },
      (status) => setWsStatus(status)
    );
  }, []);

  return (
    <div className="h-screen w-screen flex bg-gray-50 overflow-hidden font-sans">

      {/* ── Left sidebar ─────────────────────────────────────────────────── */}
      <aside className="w-80 flex-shrink-0 flex flex-col bg-white border-r border-gray-200 overflow-hidden">

        {/* Brand */}
        <div className="px-5 py-4 border-b border-gray-100">
          <div className="flex items-center gap-2">
            <span className="text-xl font-bold text-teal-700">Hali</span>
            <span className="text-xs text-gray-400 font-medium">Flood Intelligence</span>
          </div>
          <p className="text-xs text-gray-400 mt-0.5">Nairobi · Real-time monitoring</p>
        </div>

        {/* Mode toggle */}
        <div className="px-4 pt-4">
          <div className="flex rounded-lg border border-gray-200 overflow-hidden">
            <button
              onClick={() => setMode("realtime")}
              className={`flex-1 py-2 text-xs font-medium transition-colors ${
                mode === "realtime"
                  ? "bg-teal-600 text-white"
                  : "text-gray-500 hover:bg-gray-50"
              }`}
            >
              Live response
            </button>
            <button
              onClick={() => setMode("planning")}
              className={`flex-1 py-2 text-xs font-medium transition-colors ${
                mode === "planning"
                  ? "bg-teal-600 text-white"
                  : "text-gray-500 hover:bg-gray-50"
              }`}
            >
              Infrastructure
            </button>
          </div>
        </div>

        {/* Content area */}
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {mode === "realtime" ? (
            <>
              <SituationPanel />
              <div>
                <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2">
                  Recommended actions
                </p>
                <ActionCards />
              </div>

              {/* Recent alerts */}
              {recentAlerts.length > 0 && (
                <div>
                  <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2">
                    Recent alerts sent
                  </p>
                  <div className="space-y-1.5">
                    {recentAlerts.slice(0, 5).map((alert, i) => (
                      <div key={i} className="text-xs bg-blue-50 border border-blue-100 rounded-lg p-2">
                        <span className="font-medium text-blue-800">{alert.crossing_name}</span>
                        <span className="text-blue-600"> — {alert.recipient_count} recipients</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : (
            <PlanningPanel />
          )}
        </div>

        {/* Footer */}
        <div className="px-4 py-3 border-t border-gray-100">
          <p className="text-xs text-gray-400">
            All estimates declared.{" "}
            <a href="/docs/limitations" className="underline hover:text-gray-600">
              View limitations
            </a>
          </p>
        </div>
      </aside>

      {/* ── Main map area ────────────────────────────────────────────────── */}
      <main className="flex-1 relative">
        <HaliMap onCrossingClick={setSelectedCrossingId} />

        {/* Data-age stale banner */}
        {wsStatus === WS_STATUS.RECONNECTING && (
          <div className="absolute top-4 left-1/2 -translate-x-1/2 bg-amber-100 border border-amber-300 text-amber-800 text-xs px-4 py-2 rounded-full shadow-md z-20">
            ⚠ Connection lost — showing last known state
          </div>
        )}
      </main>
    </div>
  );
}
