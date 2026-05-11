/**
 * PlanningPanel — Infrastructure priority view
 *
 * Shows crossing points ranked by priority score.
 * Clicking a crossing shows the full detail card.
 * Includes CSV export for county planning departments.
 */

import { useEffect, useState } from "react";
import useStore from "../../store/useStore";
import { getInfrastructurePriority } from "../../services/api";

const PRIORITY_TIERS = {
  high: { label: "High priority", cls: "bg-red-100 text-red-700", threshold: 66 },
  medium: { label: "Medium priority", cls: "bg-amber-100 text-amber-700", threshold: 33 },
  low: { label: "Lower priority", cls: "bg-green-100 text-green-700", threshold: 0 },
};

function getPriorityTier(score) {
  if (score === null || score === undefined) return "low";
  if (score >= PRIORITY_TIERS.high.threshold) return "high";
  if (score >= PRIORITY_TIERS.medium.threshold) return "medium";
  return "low";
}

function CrossingDetailCard({ crossing, onClose }) {
  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-end sm:items-center justify-center p-4">
      <div className="bg-white rounded-xl shadow-xl max-w-md w-full p-5 max-h-[80vh] overflow-y-auto">
        <div className="flex items-start justify-between mb-4">
          <div>
            <h3 className="font-semibold text-gray-900">{crossing.name}</h3>
            <p className="text-sm text-gray-500">{crossing.river}</p>
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600 text-xl leading-none">×</button>
        </div>

        <div className="space-y-3">
          <Row label="Structure type" value={crossing.structure_type} />
          <Row label="River width" value={crossing.river_width_range_m || "Not measured"} note={crossing.river_width_range_m ? "Sentinel-2 10m measurement" : null} />
          <Row label="Estimated population within 500m" value={crossing.pop_500m_est?.toLocaleString() || "Not computed"} note="WorldPop 2020 constrained estimate" />
          <Row label="Distance to nearest alternative" value={crossing.dist_to_nearest_alt_m ? `${(crossing.dist_to_nearest_alt_m / 1000).toFixed(1)} km` : "Unknown"} />
          <Row label="Closures this year" value={crossing.closures_this_year} />
          <Row label="Documented incidents" value={crossing.documented_incident_count} note={crossing.incident_note} />
          <Row label="Priority rank score" value={crossing.priority_score !== null ? crossing.priority_score?.toFixed(1) : "Not scored"} />

          <div className="bg-teal-50 border border-teal-200 rounded-lg p-3">
            <p className="text-xs font-semibold text-teal-800 uppercase tracking-wide mb-1">Structure recommendation</p>
            <p className="text-sm font-medium text-teal-900">
              {crossing.structure_recommendation?.replace(/_/g, " ") || "Assessment needed"}
            </p>
            <p className="text-xs text-teal-700 mt-1">{crossing.structure_recommendation_disclaimer}</p>
          </div>
        </div>
      </div>
    </div>
  );
}

function Row({ label, value, note }) {
  return (
    <div className="border-b border-gray-100 pb-2">
      <p className="text-xs text-gray-500">{label}</p>
      <p className="text-sm font-medium text-gray-800">{value ?? "—"}</p>
      {note && <p className="text-xs text-gray-400 italic">{note}</p>}
    </div>
  );
}

function exportCSV(crossings) {
  const headers = [
    "Name", "River", "Structure Type", "Priority Score",
    "Population 500m Est", "Dist to Alt (m)", "River Width Min (m)",
    "River Width Max (m)", "Closures This Year", "Documented Incidents",
    "Structure Recommendation",
  ];
  const rows = crossings.map((c) => [
    c.name, c.river, c.structure_type, c.priority_score,
    c.pop_500m_est, c.dist_to_nearest_alt_m, c.river_width_min_m,
    c.river_width_max_m, c.closures_this_year, c.documented_incident_count,
    c.structure_recommendation,
  ]);

  const csv = [headers, ...rows].map((r) => r.map((v) => `"${v ?? ""}"`).join(",")).join("\n");
  const blob = new Blob([csv], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `hali_infrastructure_priority_${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export default function PlanningPanel() {
  const priorityCrossings = useStore((s) => s.priorityCrossings);
  const setPriorityCrossings = useStore((s) => s.setPriorityCrossings);
  const [loading, setLoading] = useState(false);
  const [selected, setSelected] = useState(null);

  useEffect(() => {
    setLoading(true);
    getInfrastructurePriority()
      .then((data) => setPriorityCrossings(data.crossings))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return <p className="text-sm text-gray-400 text-center py-8">Loading infrastructure data...</p>;
  }

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex items-center justify-between p-4 border-b border-gray-100">
        <div>
          <h2 className="font-semibold text-gray-800">Infrastructure Priority</h2>
          <p className="text-xs text-gray-500">{priorityCrossings.length} crossing points ranked</p>
        </div>
        <button
          onClick={() => exportCSV(priorityCrossings)}
          className="text-xs px-3 py-1.5 rounded-lg border border-gray-200 text-gray-600 hover:bg-gray-50 font-medium"
        >
          Export CSV
        </button>
      </div>

      {/* List */}
      <div className="flex-1 overflow-y-auto divide-y divide-gray-100">
        {priorityCrossings.map((crossing, i) => {
          const tier = getPriorityTier(crossing.priority_score);
          const tierStyle = PRIORITY_TIERS[tier];

          return (
            <button
              key={crossing.id}
              onClick={() => setSelected(crossing)}
              className="w-full text-left p-4 hover:bg-gray-50 transition-colors"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-start gap-3">
                  <span className="text-sm font-bold text-gray-400 mt-0.5 w-5 shrink-0">
                    {i + 1}
                  </span>
                  <div>
                    <p className="text-sm font-medium text-gray-800">{crossing.name}</p>
                    <p className="text-xs text-gray-500">{crossing.river} · {crossing.structure_type}</p>
                    <div className="flex items-center gap-3 mt-1">
                      {crossing.pop_500m_est && (
                        <span className="text-xs text-gray-400">
                          ~{crossing.pop_500m_est.toLocaleString()} people nearby
                        </span>
                      )}
                      {crossing.closures_this_year > 0 && (
                        <span className="text-xs text-amber-600">
                          {crossing.closures_this_year} closures
                        </span>
                      )}
                      {crossing.documented_fatality_count > 0 && (
                        <span className="text-xs text-red-600 font-medium">
                          {crossing.documented_fatality_count} fatalities
                        </span>
                      )}
                    </div>
                  </div>
                </div>
                <div className="flex flex-col items-end gap-1 shrink-0">
                  <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${tierStyle.cls}`}>
                    {tierStyle.label}
                  </span>
                  <span className="text-xs font-mono text-gray-400">
                    {crossing.priority_score?.toFixed(1) ?? "—"}
                  </span>
                </div>
              </div>
            </button>
          );
        })}
      </div>

      {/* Weights disclosure */}
      <div className="p-3 border-t border-gray-100 bg-gray-50">
        <p className="text-xs text-gray-400">
          Scores: demand 35% · closures 25% · incidents 20% · structure 20%.
          Weights provisional — see docs/assumptions/priority_weights.md
        </p>
      </div>

      {selected && (
        <CrossingDetailCard crossing={selected} onClose={() => setSelected(null)} />
      )}
    </div>
  );
}
