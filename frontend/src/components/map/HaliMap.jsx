/**
 * HaliMap — Main dashboard map component
 *
 * Layers (all toggleable via legend):
 *   river_risk    — river segments coloured by risk level
 *   settlements   — settlement boundaries coloured by exposure
 *   crossings     — crossing points coloured by status
 *   blockages     — probable blockage candidate markers (off by default)
 *
 * Tile layer: OpenStreetMap (free, no API key)
 * Map library: MapLibre GL JS
 *
 * Real-time updates flow: WebSocket → store → map layer data updates
 */

import { useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import useStore from "../store/useStore";

// Risk level → hex colour mapping
const RISK_COLORS = {
  LOW: "#22c55e",
  MEDIUM: "#f59e0b",
  HIGH: "#ef4444",
  CRITICAL: "#7c3aed",
  UNKNOWN: "#9ca3af",
};

// Crossing status → hex colour mapping
const STATUS_COLORS = {
  safe: "#22c55e",
  caution: "#f59e0b",
  do_not_cross: "#ef4444",
  destroyed: "#1f2937",
  unknown: "#9ca3af",
};

export default function HaliMap({ onCrossingClick }) {
  const mapContainer = useRef(null);
  const map = useRef(null);
  const [layerVisibility, setLayerVisibility] = useState({
    river_risk: true,
    crossings: true,
    blockages: false,
  });

  const riskSegments = useStore((s) => s.riskSegments);
  const crossings = useStore((s) => s.crossings);
  const blockages = useStore((s) => s.blockages);

  // ── Initialise map ─────────────────────────────────────────────────────────
  useEffect(() => {
    if (map.current) return;

    map.current = new maplibregl.Map({
      container: mapContainer.current,
      style: {
        version: 8,
        sources: {
          osm: {
            type: "raster",
            tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
            tileSize: 256,
            attribution: "© OpenStreetMap contributors",
          },
        },
        layers: [{ id: "osm", type: "raster", source: "osm" }],
      },
      center: [36.817, -1.286], // Nairobi city centre
      zoom: 11,
    });

    map.current.addControl(new maplibregl.NavigationControl(), "top-right");

    map.current.on("load", () => {
      _addRiverRiskLayer();
      _addCrossingLayer();
      _addBlockageLayer();
    });

    return () => {
      map.current?.remove();
      map.current = null;
    };
  }, []);

  // ── Update river risk layer on data change ─────────────────────────────────
  useEffect(() => {
    if (!map.current || !map.current.loaded()) return;
    const source = map.current.getSource("river_risk");
    if (source) {
      source.setData({ type: "FeatureCollection", features: riskSegments });
    }
  }, [riskSegments]);

  // ── Update crossings layer on data change ──────────────────────────────────
  useEffect(() => {
    if (!map.current || !map.current.loaded()) return;
    const source = map.current.getSource("crossings");
    if (source) {
      source.setData({ type: "FeatureCollection", features: crossings });
    }
  }, [crossings]);

  // ── Update blockages layer on data change ─────────────────────────────────
  useEffect(() => {
    if (!map.current || !map.current.loaded()) return;
    const source = map.current.getSource("blockages");
    if (source) {
      source.setData({ type: "FeatureCollection", features: blockages });
    }
  }, [blockages]);

  function _addRiverRiskLayer() {
    map.current.addSource("river_risk", {
      type: "geojson",
      data: { type: "FeatureCollection", features: [] },
    });

    map.current.addLayer({
      id: "river_risk_line",
      type: "line",
      source: "river_risk",
      layout: { "line-join": "round", "line-cap": "round" },
      paint: {
        "line-color": [
          "match",
          ["get", "risk_level"],
          "LOW", RISK_COLORS.LOW,
          "MEDIUM", RISK_COLORS.MEDIUM,
          "HIGH", RISK_COLORS.HIGH,
          "CRITICAL", RISK_COLORS.CRITICAL,
          RISK_COLORS.UNKNOWN,
        ],
        "line-width": [
          "match",
          ["get", "risk_level"],
          "CRITICAL", 6,
          "HIGH", 5,
          "MEDIUM", 3,
          2,
        ],
        "line-opacity": 0.9,
      },
    });
  }

  function _addCrossingLayer() {
    map.current.addSource("crossings", {
      type: "geojson",
      data: { type: "FeatureCollection", features: [] },
    });

    // Outer ring — white border for readability
    map.current.addLayer({
      id: "crossings_border",
      type: "circle",
      source: "crossings",
      paint: {
        "circle-radius": 11,
        "circle-color": "#ffffff",
        "circle-opacity": 0.9,
      },
    });

    // Inner circle — status colour
    map.current.addLayer({
      id: "crossings_fill",
      type: "circle",
      source: "crossings",
      paint: {
        "circle-radius": 8,
        "circle-color": [
          "match",
          ["get", "current_status"],
          "safe", STATUS_COLORS.safe,
          "caution", STATUS_COLORS.caution,
          "do_not_cross", STATUS_COLORS.do_not_cross,
          "destroyed", STATUS_COLORS.destroyed,
          STATUS_COLORS.unknown,
        ],
        "circle-opacity": 1.0,
      },
    });

    // Click handler
    map.current.on("click", "crossings_fill", (e) => {
      const feature = e.features[0];
      if (feature) {
        onCrossingClick?.(feature.properties.id);
      }
    });

    map.current.on("mouseenter", "crossings_fill", () => {
      map.current.getCanvas().style.cursor = "pointer";
    });
    map.current.on("mouseleave", "crossings_fill", () => {
      map.current.getCanvas().style.cursor = "";
    });
  }

  function _addBlockageLayer() {
    map.current.addSource("blockages", {
      type: "geojson",
      data: { type: "FeatureCollection", features: [] },
    });

    map.current.addLayer({
      id: "blockages_markers",
      type: "circle",
      source: "blockages",
      layout: { visibility: "none" }, // off by default
      paint: {
        "circle-radius": 7,
        "circle-color": "#f97316",
        "circle-stroke-color": "#ffffff",
        "circle-stroke-width": 2,
        "circle-opacity": 0.85,
      },
    });
  }

  function toggleLayer(layerId) {
    const mapLayerId =
      layerId === "river_risk"
        ? "river_risk_line"
        : layerId === "crossings"
        ? "crossings_fill"
        : "blockages_markers";

    const current = layerVisibility[layerId];
    const visibility = current ? "none" : "visible";

    map.current.setLayoutProperty(mapLayerId, "visibility", visibility);
    if (layerId === "crossings") {
      map.current.setLayoutProperty("crossings_border", "visibility", visibility);
    }

    setLayerVisibility((v) => ({ ...v, [layerId]: !current }));
  }

  return (
    <div className="relative w-full h-full">
      <div ref={mapContainer} className="w-full h-full" />

      {/* Layer legend */}
      <div className="absolute bottom-6 left-4 bg-white rounded-lg shadow-md p-3 text-xs space-y-2 z-10">
        <p className="font-semibold text-gray-700 text-xs uppercase tracking-wide mb-1">Layers</p>

        <button
          onClick={() => toggleLayer("river_risk")}
          className={`flex items-center gap-2 w-full text-left ${layerVisibility.river_risk ? "opacity-100" : "opacity-40"}`}
        >
          <span className="w-6 h-1.5 bg-red-500 rounded inline-block" />
          River risk
        </button>

        <button
          onClick={() => toggleLayer("crossings")}
          className={`flex items-center gap-2 w-full text-left ${layerVisibility.crossings ? "opacity-100" : "opacity-40"}`}
        >
          <span className="w-3 h-3 rounded-full bg-green-500 inline-block" />
          Crossings
        </button>

        <button
          onClick={() => toggleLayer("blockages")}
          className={`flex items-center gap-2 w-full text-left ${layerVisibility.blockages ? "opacity-100" : "opacity-40"}`}
        >
          <span className="w-3 h-3 rounded-full bg-orange-500 inline-block" />
          Blockages
        </button>
      </div>

      {/* Risk legend */}
      <div className="absolute bottom-6 right-4 bg-white rounded-lg shadow-md p-3 text-xs space-y-1.5 z-10">
        <p className="font-semibold text-gray-700 text-xs uppercase tracking-wide mb-1">Risk level</p>
        {[
          ["LOW", "bg-green-500"],
          ["MEDIUM", "bg-amber-500"],
          ["HIGH", "bg-red-500"],
          ["CRITICAL", "bg-purple-700"],
        ].map(([label, cls]) => (
          <div key={label} className="flex items-center gap-2">
            <span className={`w-3 h-3 rounded-sm inline-block ${cls}`} />
            {label}
          </div>
        ))}
      </div>
    </div>
  );
}
