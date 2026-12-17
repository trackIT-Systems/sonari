"use client";
import { divIcon } from "leaflet";
import { useEffect, useMemo, useRef, useState } from "react";
import { useMap } from "react-leaflet/hooks";
import { Marker as LeafletMarker } from "react-leaflet/Marker";
import { Popup } from "react-leaflet/Popup";
import "leaflet/dist/leaflet.css";

// Tabler "map-pin" (the icon set of icons.tsx), as markup: Leaflet's divIcon takes an HTML string.
const MAP_PIN = `
<svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" class="w-6 h-6">
  <path d="M9 11a3 3 0 1 0 6 0a3 3 0 0 0 -6 0" />
  <path d="M17.657 16.657l-4.243 4.243a2 2 0 0 1 -2.827 0l-4.244 -4.243a8 8 0 1 1 11.314 0" />
</svg>
`;

type Position = {
  lat: number | null;
  lng: number | null;
};

export default function Marker({
  center,
  onChange,
  draggable = true,
  updateOnChange = false,
}: {
  center: Position;
  draggable?: boolean;
  onChange?: (position: Position) => void;
  updateOnChange?: boolean;
}) {
  const [position, setPosition] = useState<Position>(center);
  const map = useMap();

  // Update the map position when the marker position changes
  // and refocus the map on the marker
  useEffect(() => {
    if (center.lat == null || center.lng == null) return;
    if (isNaN(center.lat) || isNaN(center.lng)) return;

    setPosition(center);

    if (updateOnChange) {
      // @ts-ignore
      map.flyTo(center, 12);
    }
  }, [center, updateOnChange, map]);

  const markerRef = useRef(null);
  const eventHandlers = useMemo(
    () => ({
      dragend() {
        const marker = markerRef.current;
        if (marker != null) {
          // @ts-ignore
          const latlng = marker.getLatLng();
          setPosition(latlng);
          onChange?.(latlng);
        }
      },
    }),
    [onChange],
  );

  return (
    <LeafletMarker
      draggable={draggable}
      eventHandlers={eventHandlers}
      position={{
        lat: position.lat ?? 0,
        lng: position.lng ?? 0,
      }}
      ref={markerRef}
      icon={divIcon({
        className: "marker text-brand-500 fill-brand-500",
        html: MAP_PIN,
      })}
    >
      <Popup minWidth={90}>
        <span>
          Lat: {position.lat}, Lon: {position.lng}
        </span>
      </Popup>
    </LeafletMarker>
  );
}
