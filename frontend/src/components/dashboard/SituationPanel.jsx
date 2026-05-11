/**
 * SituationPanel — Auto-generated plain English situation summary
 *
 * Derived from live store state via getSituationSummary().
 * No jargon. No numbers that require axis-reading.
 * Designed to be read aloud in an emergency briefing.
 */

import useStore from "../../store/useStore";

const SEVERITY_STYLES = {
  low: {
    bg: "bg-green-50",
    border: "border-green-200",
    dot: "bg-green-500",
    label: "All clear",
    labelColor: "text-green-700",
  },
  high: {
    bg: "bg-amber-50",
    border: "border-amber-300",
    dot: "bg-amber-500",
    label: "Elevated risk",
    labelColor: "text-amber-700",
  },
  critical: {
    bg: "bg-red-50",
    border: "border-red-300",
    dot: "bg-red-600",
    label: "Critical alert",
    labelColor: "text-red-700",
  },
};

export default function SituationPanel() {
  const summary = useStore((s) => s.getSituationSummary());
  const lastUpdated = useStore((s) => s.lastUpdated);
  const wsStatus = useStore((s) => s.wsStatus);

  const style = SEVERITY_STYLES[summary.severity] || SEVERITY_STYLES.low;
  const dataAgeMinutes = lastUpdated
    ? Math.round((Date.now() - lastUpdated) / 60000)
    : null;

  return (
    <div className={`rounded-lg border p-4 ${style.bg} ${style.border}`}>
      {/* Status badge */}
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <span className={`w-2.5 h-2.5 rounded-full ${style.dot} animate-pulse`} />
          <span className={`text-xs font-semibold uppercase tracking-wide ${style.labelColor}`}>
            {style.label}
          </span>
        </div>
        <div className="text-xs text-gray-400">
          {wsStatus === "connected" ? (
            <span className="text-green-600">● Live</span>
          ) : (
            <span className="text-amber-600">⟳ Reconnecting</span>
          )}
        </div>
      </div>

      {/* Headline */}
      <p className="text-sm font-medium text-gray-800 leading-snug mb-1">
        {summary.headline}
      </p>

      {/* Detail */}
      {summary.detail && (
        <p className="text-xs text-gray-600 leading-relaxed">{summary.detail}</p>
      )}

      {/* Data age */}
      {dataAgeMinutes !== null && (
        <p className="text-xs text-gray-400 mt-2">
          {dataAgeMinutes === 0
            ? "Updated just now"
            : `Last updated ${dataAgeMinutes} minute${dataAgeMinutes !== 1 ? "s" : ""} ago`}
          {wsStatus !== "connected" && dataAgeMinutes > 5 && (
            <span className="ml-1 text-amber-600">(connection lost — showing last known state)</span>
          )}
        </p>
      )}
    </div>
  );
}
