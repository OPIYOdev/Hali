/**
 * Zustand Global Store — Hali Dashboard
 *
 * Single source of truth for all dashboard state.
 * WebSocket messages update this store directly.
 * Components subscribe to slices they need.
 */

import { create } from "zustand";

const useStore = create((set, get) => ({
  // ── Connection ─────────────────────────────────────────────────────────────
  wsStatus: "disconnected",
  lastUpdated: null,

  setWsStatus: (status) => set({ wsStatus: status }),

  // ── Dashboard mode ─────────────────────────────────────────────────────────
  // "realtime" = before/during flood view
  // "planning" = infrastructure planning view
  mode: "realtime",
  setMode: (mode) => set({ mode }),

  // ── River risk segments ───────────────────────────────────────────────────
  riskSegments: [],
  riskSegmentsLoading: false,
  setRiskSegments: (segments) =>
    set({ riskSegments: segments, lastUpdated: new Date() }),
  updateSegmentRisk: (segmentId, riskLevel, riskScore) =>
    set((state) => ({
      riskSegments: state.riskSegments.map((s) =>
        s.properties.id === segmentId
          ? { ...s, properties: { ...s.properties, risk_level: riskLevel, risk_score: riskScore } }
          : s
      ),
      lastUpdated: new Date(),
    })),

  // ── Crossing points ───────────────────────────────────────────────────────
  crossings: [],
  crossingsLoading: false,
  selectedCrossingId: null,
  setCrossings: (crossings) => set({ crossings }),
  setSelectedCrossing: (id) => set({ selectedCrossingId: id }),
  updateCrossingStatus: (crossingId, status) =>
    set((state) => ({
      crossings: state.crossings.map((c) =>
        c.properties.id === crossingId
          ? { ...c, properties: { ...c.properties, current_status: status } }
          : c
      ),
      lastUpdated: new Date(),
    })),

  // ── Blockage candidates ───────────────────────────────────────────────────
  blockages: [],
  blockagesLoading: false,
  setBlockages: (blockages) => set({ blockages }),

  // ── Active flood events ───────────────────────────────────────────────────
  floodEvents: [],
  activeFloodEvent: null,
  setFloodEvents: (events) => set({ floodEvents: events }),
  setActiveFloodEvent: (event) => set({ activeFloodEvent: event }),

  // ── Infrastructure priority ───────────────────────────────────────────────
  priorityCrossings: [],
  priorityLoading: false,
  setPriorityCrossings: (crossings) => set({ priorityCrossings: crossings }),

  // ── Decision log ──────────────────────────────────────────────────────────
  decisions: [],
  setDecisions: (decisions) => set({ decisions }),
  addDecision: (decision) =>
    set((state) => ({ decisions: [decision, ...state.decisions] })),

  // ── Alert log ─────────────────────────────────────────────────────────────
  recentAlerts: [],
  addAlert: (alert) =>
    set((state) => ({
      recentAlerts: [alert, ...state.recentAlerts].slice(0, 20),
    })),

  // ── Situation summary (derived, computed on demand) ───────────────────────
  getSituationSummary: () => {
    const { riskSegments, crossings, floodEvents } = get();

    const criticalSegments = riskSegments.filter(
      (s) => s.properties?.risk_level === "CRITICAL"
    );
    const highSegments = riskSegments.filter(
      (s) => s.properties?.risk_level === "HIGH"
    );
    const dangerousCrossings = crossings.filter(
      (c) =>
        c.properties?.current_status === "do_not_cross" ||
        c.properties?.current_status === "destroyed"
    );
    const cautionCrossings = crossings.filter(
      (c) => c.properties?.current_status === "caution"
    );

    if (criticalSegments.length === 0 && highSegments.length === 0) {
      return {
        severity: "low",
        headline: "No significant flood risk detected at this time.",
        detail: "All monitored river segments are within safe levels.",
      };
    }

    const topSegment =
      criticalSegments[0] || highSegments[0];
    const segmentName = topSegment?.properties?.name || "a monitored river";
    const ratio = topSegment?.properties?.bank_fill_ratio;
    const ratioText = ratio ? `${Math.round(ratio * 100)}%` : "elevated";

    return {
      severity: criticalSegments.length > 0 ? "critical" : "high",
      headline: `${segmentName} is at ${ratioText} bank capacity.`,
      detail: [
        criticalSegments.length > 0
          ? `${criticalSegments.length} river segment${criticalSegments.length > 1 ? "s" : ""} at CRITICAL risk.`
          : null,
        highSegments.length > 0
          ? `${highSegments.length} segment${highSegments.length > 1 ? "s" : ""} at HIGH risk.`
          : null,
        dangerousCrossings.length > 0
          ? `${dangerousCrossings.length} crossing point${dangerousCrossings.length > 1 ? "s" : ""} closed.`
          : null,
        cautionCrossings.length > 0
          ? `${cautionCrossings.length} crossing${cautionCrossings.length > 1 ? "s" : ""} at caution.`
          : null,
      ]
        .filter(Boolean)
        .join(" "),
    };
  },

  // ── Action recommendations (derived) ─────────────────────────────────────
  getActionRecommendations: () => {
    const { riskSegments, crossings, blockages } = get();

    const recommendations = [];

    // Critical or high risk → check for blockages to clear
    const criticalOrHigh = riskSegments.filter((s) =>
      ["CRITICAL", "HIGH"].includes(s.properties?.risk_level)
    );

    if (criticalOrHigh.length > 0 && blockages.length > 0) {
      const topBlockage = blockages[0];
      recommendations.push({
        id: `blockage_${topBlockage.properties?.id}`,
        type: "clear_blockage",
        label: "Clear probable drainage blockage",
        detail: "Field verification required before crew deployment.",
        location: topBlockage.properties?.waterway_ref || "mapped waterway",
        time_sensitivity: "within_2h",
        confidence: topBlockage.properties?.confidence_score,
      });
    }

    // Crossings at do_not_cross near at-risk settlements
    const closedCrossings = crossings.filter(
      (c) => c.properties?.current_status === "do_not_cross"
    );
    if (closedCrossings.length > 0) {
      recommendations.push({
        id: "alert_dispatch",
        type: "alert_dispatch",
        label: `Send crossing alerts`,
        detail: `${closedCrossings.length} crossing${closedCrossings.length > 1 ? "s" : ""} are closed — registered residents may not be aware.`,
        location: closedCrossings.map((c) => c.properties?.name).join(", "),
        time_sensitivity: "immediate",
      });
    }

    // Critical risk + large estimated population
    const criticalWithExposure = criticalOrHigh.filter(
      (s) => s.properties?.risk_level === "CRITICAL"
    );
    if (criticalWithExposure.length > 0) {
      recommendations.push({
        id: "evacuation_assessment",
        type: "evacuate",
        label: "Assess evacuation readiness",
        detail: "CRITICAL river risk detected. Review downstream settlement exposure and confirm evacuation routes are clear.",
        location: criticalWithExposure.map((s) => s.properties?.river).join(", "),
        time_sensitivity: "immediate",
      });
    }

    return recommendations.slice(0, 3); // Maximum 3 action cards
  },
}));

export default useStore;
