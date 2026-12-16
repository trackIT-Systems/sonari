import type { SoundEventAnnotation, Tag } from "@/types";

type TagSource = NonNullable<SoundEventAnnotation["tag_sources"]>[number];

/** The source of each shown tag of an event, by `key:value`. */
export function tagSourcesByTag(event: SoundEventAnnotation): Map<string, TagSource> {
  return new Map((event.tag_sources ?? []).map((source) => [`${source.key}:${source.value}`, source]));
}

export function tagSourceMarker(source: TagSource | undefined): { symbol: string; title: string } | null {
  if (source == null) return null;
  if (source.overrides_model) {
    return { symbol: "✎", title: "A human label: it replaces the model's label" };
  }
  if (source.differs_from_detector) {
    return {
      symbol: "≠",
      title:
        source.source_class === "passes"
          ? "The pass label differs from the detector label"
          : "The species list changed the detector label",
    };
  }
  return null;
}

/** A small marker after a tag where a human label overrides the model or a stage changed it. */
export default function TagSourceMarker({ tag, sources }: { tag: Tag; sources: Map<string, TagSource> }) {
  const marker = tagSourceMarker(sources.get(`${tag.key}:${tag.value}`));
  if (marker == null) return null;
  return (
    <span
      className="-ml-0.5 cursor-help text-xs font-semibold text-amber-600 dark:text-amber-400"
      title={marker.title}
      aria-label={marker.title}
    >
      {marker.symbol}
    </span>
  );
}
