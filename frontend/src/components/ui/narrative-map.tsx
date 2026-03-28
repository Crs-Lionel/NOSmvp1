"use client";

import { useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";

type MapLocation = {
  id: string;
  label: string;
  type?: string;
  geometry?: { coordinates?: [number, number] } | null;
};

type MapData = {
  locations?: MapLocation[];
  summary?: { location_count?: number; geometry_available?: boolean };
};

type GeocodedLocation = MapLocation & { coords: [number, number] };

// Dark base style â€” CARTO Dark Matter, no API key required
const MAP_STYLE = "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json";

async function geocodeName(name: string): Promise<[number, number] | null> {
  try {
    const res = await fetch(
      `https://nominatim.openstreetmap.org/search?q=${encodeURIComponent(name)}&format=json&limit=1`,
      {
        headers: {
          "User-Agent": "NarrativeOS/1.0 (intelligence platform)",
          "Accept-Language": "en",
        },
      }
    );
    if (!res.ok) return null;
    const data = await res.json();
    if (data?.[0]?.lon && data?.[0]?.lat) {
      return [parseFloat(data[0].lon), parseFloat(data[0].lat)];
    }
  } catch {
    // Nominatim unavailable â€” gracefully degrade
  }
  return null;
}

async function geocodeAll(
  locations: MapLocation[],
  onProgress: (geocoded: GeocodedLocation[]) => void
): Promise<GeocodedLocation[]> {
  const results: GeocodedLocation[] = [];

  for (const loc of locations) {
    // Use backend-supplied geometry if available
    const backendCoords = loc.geometry?.coordinates;
    if (
      backendCoords &&
      backendCoords.length === 2 &&
      isFinite(backendCoords[0]) &&
      isFinite(backendCoords[1])
    ) {
      results.push({ ...loc, coords: backendCoords });
      onProgress([...results]);
      continue;
    }

    // Otherwise geocode via Nominatim
    const coords = await geocodeName(loc.label);
    if (coords) {
      results.push({ ...loc, coords });
      onProgress([...results]);
    }

    // Respect Nominatim rate limit: 1 req/sec
    await new Promise((r) => setTimeout(r, 1050));
  }

  return results;
}

function buildGeoJSON(
  locations: GeocodedLocation[]
): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: locations.map((loc) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: loc.coords },
      properties: { label: loc.label, id: loc.id },
    })),
  };
}

export function NarrativeMap({ mapData }: { mapData: MapData }) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const [geocoded, setGeocoded] = useState<GeocodedLocation[]>([]);
  const [ungeocodable, setUngeocodable] = useState<string[]>([]);
  const [status, setStatus] = useState<"idle" | "geocoding" | "done" | "error">("idle");

  const locations = mapData?.locations ?? [];

  // Initialise the map once
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: MAP_STYLE,
      center: [0, 20],
      zoom: 1.4,
      attributionControl: false,
    });

    map.addControl(
      new maplibregl.AttributionControl({ compact: true }),
      "bottom-right"
    );
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

    map.on("load", () => {
      map.addSource("locations", {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] },
      });

      // Halo ring
      map.addLayer({
        id: "location-halo",
        type: "circle",
        source: "locations",
        paint: {
          "circle-radius": 14,
          "circle-color": "rgba(212,212,212,0.08)",
          "circle-stroke-color": "rgba(212,212,212,0.25)",
          "circle-stroke-width": 1,
        },
      });

      // Core dot
      map.addLayer({
        id: "location-dot",
        type: "circle",
        source: "locations",
        paint: {
          "circle-radius": 5,
          "circle-color": "#d4d4d4",
          "circle-stroke-color": "#f0f0f0",
          "circle-stroke-width": 1.5,
        },
      });

      // Label
      map.addLayer({
        id: "location-label",
        type: "symbol",
        source: "locations",
        layout: {
          "text-field": ["get", "label"],
          "text-size": 11,
          "text-offset": [0, 1.6],
          "text-anchor": "top",
          "text-max-width": 8,
        },
        paint: {
          "text-color": "#eff6fb",
          "text-halo-color": "#08121e",
          "text-halo-width": 1.5,
        },
      });

      // Tooltip popup on hover
      const popup = new maplibregl.Popup({
        closeButton: false,
        closeOnClick: false,
        className: "nos-popup",
      });

      map.on("mouseenter", "location-dot", (e) => {
        map.getCanvas().style.cursor = "pointer";
        const feature = e.features?.[0];
        if (!feature) return;
        const coords = (feature.geometry as GeoJSON.Point).coordinates as [number, number];
        popup
          .setLngLat(coords)
          .setHTML(
            `<p style="font-size:11px;color:#eff6fb;margin:0;padding:4px 6px;">${feature.properties?.label}</p>`
          )
          .addTo(map);
      });

      map.on("mouseleave", "location-dot", () => {
        map.getCanvas().style.cursor = "";
        popup.remove();
      });
    });

    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Geocode locations and update the map source
  useEffect(() => {
    if (locations.length === 0 || status !== "idle") return;

    setStatus("geocoding");

    geocodeAll(locations, (partial) => {
      setGeocoded(partial);
      const map = mapRef.current;
      if (!map || !map.isStyleLoaded()) return;
      const src = map.getSource("locations") as maplibregl.GeoJSONSource | undefined;
      src?.setData(buildGeoJSON(partial));
    }).then((all) => {
      setGeocoded(all);
      const geocodedIds = new Set(all.map((l) => l.id));
      setUngeocodable(
        locations.filter((l) => !geocodedIds.has(l.id)).map((l) => l.label)
      );
      setStatus("done");

      // Fit map to all geocoded points
      const map = mapRef.current;
      if (!map || all.length === 0) return;

      const src = map.getSource("locations") as maplibregl.GeoJSONSource | undefined;
      src?.setData(buildGeoJSON(all));

      if (all.length === 1) {
        map.flyTo({ center: all[0].coords, zoom: 4 });
      } else {
        const bounds = all.reduce(
          (b, loc) => b.extend(loc.coords),
          new maplibregl.LngLatBounds(all[0].coords, all[0].coords)
        );
        map.fitBounds(bounds, { padding: 80, maxZoom: 6 });
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [locations.length, status]);

  if (locations.length === 0) {
    return (
      <div className="flex h-48 items-center justify-center rounded-2xl border border-shell-border/60 bg-shell-panel/90">
        <p className="text-xs text-shell-muted/60">No geospatial data for this narrative.</p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {/* Status bar */}
      <div className="flex items-center justify-between">
        <p className="text-xs uppercase tracking-[0.18em] text-shell-muted">
          Geospatial â€” {locations.length} location{locations.length !== 1 ? "s" : ""}
        </p>
        <span className="text-[10px] text-shell-muted/60">
          {status === "geocoding" && `Geocodingâ€¦ ${geocoded.length}/${locations.length}`}
          {status === "done" && `${geocoded.length} pinned`}
        </span>
      </div>

      {/* Map container */}
      <div className="relative overflow-hidden rounded-2xl border border-shell-border/60" style={{ height: "300px" }}>
        <div ref={containerRef} className="h-full w-full" />

        {/* Loading overlay */}
        {status === "geocoding" && geocoded.length === 0 && (
          <div className="absolute inset-0 flex items-center justify-center bg-shell-bg/60 backdrop-blur-sm">
            <p className="text-xs text-shell-muted animate-pulse">Geocoding locationsâ€¦</p>
          </div>
        )}
      </div>

      {/* Ungeocodable fallback list */}
      {ungeocodable.length > 0 && (
        <div className="rounded-xl border border-shell-border/60 bg-shell-panel/90 px-4 py-3">
          <p className="text-[10px] uppercase tracking-wide text-shell-muted/60 mb-2">
            Could not pin ({ungeocodable.length})
          </p>
          <div className="flex flex-wrap gap-2">
            {ungeocodable.map((label) => (
              <span
                key={label}
                className="rounded-full border border-shell-border/60 bg-shell-panel/90 px-2.5 py-1 text-xs text-shell-muted"
              >
                {label}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Popup styling */}
      <style>{`
        .nos-popup .maplibregl-popup-content {
          background: #111111;
          border: 1px solid rgba(255,255,255,0.1);
          border-radius: 8px;
          padding: 0;
          box-shadow: 0 4px 24px rgba(0,0,0,0.5);
        }
        .nos-popup .maplibregl-popup-tip {
          border-top-color: #111111;
        }
      `}</style>
    </div>
  );
}
