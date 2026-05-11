/**
 * ActionCards — Ranked intervention recommendations
 *
 * Maximum 3 cards. Each card is a recommendation only —
 * the official clicks to log that they have acted, not to
 * trigger any automated action.
 *
 * Time sensitivity badges:
 *   immediate  — act now
 *   within_2h  — act within 2 hours
 *   within_6h  — act within 6 hours
 */

import { useState } from "react";
import useStore from "../../store/useStore";
import { logDecision } from "../../services/api";

const TIME_SENSITIVITY = {
  immediate: { label: "Act now", cls: "bg-red-100 text-red-700" },
  within_2h: { label: "Within 2h", cls: "bg-amber-100 text-amber-700" },
  within_6h: { label: "Within 6h", cls: "bg-blue-100 text-blue-700" },
};

const ACTION_ICONS = {
  evacuate: "⚠",
  alert_dispatch: "📱",
  clear_blockage: "🔧",
  pre_position: "📦",
  other: "•",
};

function DecisionModal({ recommendation, onClose, onConfirm }) {
  const [notes, setNotes] = useState("");

  return (
    <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
      <div className="bg-white rounded-xl shadow-xl max-w-sm w-full p-5">
        <h3 className="font-semibold text-gray-800 mb-1">Log action taken</h3>
        <p className="text-sm text-gray-500 mb-4">{recommendation.label}</p>

        <textarea
          className="w-full border border-gray-200 rounded-lg p-3 text-sm resize-none h-24 focus:outline-none focus:ring-2 focus:ring-teal-500"
          placeholder="Optional: note what was done, who was contacted, outcome..."
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
        />

        <div className="flex gap-2 mt-3">
          <button
            onClick={onClose}
            className="flex-1 py-2 rounded-lg border border-gray-200 text-sm text-gray-600 hover:bg-gray-50"
          >
            Cancel
          </button>
          <button
            onClick={() => onConfirm(notes)}
            className="flex-1 py-2 rounded-lg bg-teal-600 text-white text-sm font-medium hover:bg-teal-700"
          >
            Confirm logged
          </button>
        </div>
      </div>
    </div>
  );
}

export default function ActionCards() {
  const recommendations = useStore((s) => s.getActionRecommendations());
  const addDecision = useStore((s) => s.addDecision);
  const [confirmingId, setConfirmingId] = useState(null);
  const [logged, setLogged] = useState(new Set());

  const confirmingRec = recommendations.find((r) => r.id === confirmingId);

  async function handleConfirm(notes) {
    if (!confirmingRec) return;
    try {
      const result = await logDecision({
        action_taken: confirmingRec.label,
        action_type: confirmingRec.type,
        notes,
        taken_by: "dashboard_user",
      });
      addDecision(result);
      setLogged((prev) => new Set([...prev, confirmingRec.id]));
    } catch (e) {
      console.error("Failed to log decision", e);
    } finally {
      setConfirmingId(null);
    }
  }

  if (recommendations.length === 0) {
    return (
      <div className="text-sm text-gray-400 text-center py-4">
        No immediate actions recommended.
      </div>
    );
  }

  return (
    <>
      <div className="space-y-2">
        {recommendations.map((rec, i) => {
          const timeBadge = TIME_SENSITIVITY[rec.time_sensitivity] || TIME_SENSITIVITY.within_6h;
          const isLogged = logged.has(rec.id);

          return (
            <div
              key={rec.id}
              className={`rounded-lg border p-3 transition-opacity ${
                isLogged ? "opacity-50 border-gray-100 bg-gray-50" : "border-gray-200 bg-white"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-start gap-2 flex-1 min-w-0">
                  <span className="text-base mt-0.5 shrink-0">
                    {ACTION_ICONS[rec.type] || "•"}
                  </span>
                  <div className="min-w-0">
                    <p className="text-sm font-medium text-gray-800 leading-snug">
                      {rec.label}
                    </p>
                    <p className="text-xs text-gray-500 mt-0.5 truncate">{rec.detail}</p>
                    <p className="text-xs text-gray-400 mt-0.5">{rec.location}</p>
                  </div>
                </div>
                <div className="flex flex-col items-end gap-2 shrink-0">
                  <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${timeBadge.cls}`}>
                    {timeBadge.label}
                  </span>
                  {isLogged ? (
                    <span className="text-xs text-green-600 font-medium">✓ Logged</span>
                  ) : (
                    <button
                      onClick={() => setConfirmingId(rec.id)}
                      className="text-xs px-3 py-1 rounded-lg bg-teal-600 text-white hover:bg-teal-700 font-medium"
                    >
                      Log action
                    </button>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {confirmingRec && (
        <DecisionModal
          recommendation={confirmingRec}
          onClose={() => setConfirmingId(null)}
          onConfirm={handleConfirm}
        />
      )}
    </>
  );
}
