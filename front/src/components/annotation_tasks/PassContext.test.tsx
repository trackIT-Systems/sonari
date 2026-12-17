import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import PassContext from "./PassContext";

import type { SoundEventAnnotation, Tag } from "@/types";

let nextTagId = 1;

function tag(key: string, value: string): Tag {
  return { id: nextTagId++, key, value } as Tag;
}

function event(id: number, start: number, tags: Tag[]): SoundEventAnnotation {
  return {
    id,
    annotation_task_id: 1,
    recording_id: 1,
    geometry_type: "BoundingBox",
    geometry: { type: "BoundingBox", coordinates: [start, 1000, start + 0.01, 2000] },
    created_on: new Date(0),
    tags,
    no_pass: false,
    tag_sources: [],
  } as unknown as SoundEventAnnotation;
}

afterEach(cleanup);

describe("PassContext", () => {
  const p1 = tag("pass", "p1");
  const p2 = tag("pass", "p2");
  const p3 = tag("pass", "p3");
  const tracked = tag("pass_state", "tracked");
  const events = [
    event(1, 0.1, [p1, tracked]),
    event(2, 0.2, [p2, tracked]),
    event(3, 0.3, [p2, tag("pass_state", "buzz")]),
    event(4, 0.4, [p3, tracked]),
    event(5, 0.5, [p3, tracked]),
    event(6, 0.6, [p3, tracked]),
  ];

  it("shows the pass, the call and the neighbouring passes with their calls", () => {
    const onSelect = vi.fn();
    render(
      <PassContext
        soundEventAnnotation={events[1]}
        allSoundEventAnnotations={events}
        onSelectSoundEventAnnotation={onSelect}
      />,
    );

    expect(screen.getByText("Pass 2")).toBeTruthy();
    expect(screen.getByText("Call 1 of 2")).toBeTruthy();
    // Tracked is bookkeeping, not shown.
    expect(screen.queryByText("Tracked call")).toBeNull();

    fireEvent.click(screen.getByText(/Pass 3 · 3 calls/));
    expect(onSelect).toHaveBeenCalledWith(events[3]);
    fireEvent.click(screen.getByText(/Pass 1 · 1 call$/));
    expect(onSelect).toHaveBeenCalledWith(events[0]);
    fireEvent.click(screen.getByText("Next in pass"));
    expect(onSelect).toHaveBeenCalledWith(events[2]);
  });

  it("names a feeding buzz and has no previous pass on the first one", () => {
    render(
      <PassContext soundEventAnnotation={events[2]} allSoundEventAnnotations={events.slice(1, 3)} />,
    );
    expect(screen.getByText("Feeding buzz")).toBeTruthy();
    expect(screen.getByText("Previous pass").closest("button")?.disabled).toBe(true);
    expect(screen.getByText("Next pass").closest("button")?.disabled).toBe(true);
  });
});
