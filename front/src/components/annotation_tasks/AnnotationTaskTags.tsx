import { useMemo, useCallback, useState, useRef, useEffect } from "react";
import { createPortal } from "react-dom";
import Card from "@/components/Card";
import Empty from "@/components/Empty";
import { H4 } from "@/components/Headings";
import { TagsIcon, BackIcon } from "@/components/icons";
import TagComponent, { TagCount, getTagKey } from "@/components/tags/Tag";
import TagSearchBar from "@/components/tags/TagSearchBar";
import SearchMenu from "../search/SearchMenu";
import Button from "../Button";
import { Popover, PopoverButton, PopoverPanel } from "@headlessui/react";
import KeyboardKey from "../KeyboardKey";
import type { AnnotationTask, Tag, SoundEventAnnotation } from "@/types";
import {
  ADD_TAG_SHORTCUT,
  ADD_TO_TAGGED_TAG_SHORTCUT,
  ADD_UNTAGGED_TAG_SHORTCUT,
  REPLACE_TAG_SHORTCUT,
  getSpecialKeyLabel,
} from "@/utils/keyboard";
import { isTagVisible } from "@/utils/passes";
import { groupReplaceOptions } from "@/utils/soundEventTagReplace";
import useSpeciesGroups from "@/hooks/api/useSpeciesGroups";
import type { TagVisibilityFilter } from "@/utils/passes";
import { useTagSearch } from "@/components/tags/SpeciesDisplayContext";
import TagMatchHint from "@/components/tags/TagMatchHint";

/** Search over tag options: a species tag is found by every name of its species (sonari#160). */
function useTagOptionSearch<T extends { tag: { key: string; value: string } }>() {
  const tagSearch = useTagSearch();
  return useMemo(
    () => ({
      search: (query: string, options: T[]) => tagSearch.rank(query, options, (option) => option.tag),
      hint: (query: string, option: T) => (query ? tagSearch.hint(query, option.tag) : null),
    }),
    [tagSearch],
  );
}

function NoTags() {
  return (
    <Empty padding="p-2">No sound event annotation tags in this annotation task.</Empty>
  );
}

const allTag: Tag = { key: "all", value: "tags" }
// Pseudo tag key for the "all species of group X" options in the replace list.
const GROUP_REPLACE_KEY = "__group_replace__";

export function TagReplacePanel({
  taskTags,
  onReplaceTag,
  onReplaceGroup,
}: {
  taskTags: { tag: Tag; count: number }[];
  onReplaceTag: (oldTag: Tag | null, newTag: Tag) => void;
  /** Replace all species of a group (a genus label such as Myotis or Nyctalus) with the group tag. */
  onReplaceGroup?: (group: string) => void;
}) {
  const tagOptionSearch = useTagOptionSearch<{ tag: Tag; count: number }>();
  const [selectedTagWithCount, setSelectedTagWithCount] = useState<{ tag: Tag; count: number } | null>(null);

  // Calculate total count
  const totalCount = useMemo(() =>
    taskTags.reduce((sum, { count }) => sum + count, 0),
    [taskTags]
  );

  const speciesGroups = useSpeciesGroups();
  const groupOptions = useMemo(
    () => (onReplaceGroup ? groupReplaceOptions(taskTags, speciesGroups) : []),
    [taskTags, onReplaceGroup, speciesGroups],
  );

  const allOptions = useMemo(() => {
    if (taskTags.length == 0) {
      return taskTags
    }
    const groupTagOptions = groupOptions.map(({ group, count }) => ({
      tag: { key: GROUP_REPLACE_KEY, value: group },
      count,
    }));
    return [{ tag: allTag, count: totalCount }, ...groupTagOptions, ...taskTags]
  }, [taskTags, totalCount, groupOptions]);

  if (selectedTagWithCount === null) {
    return (
      <div className="p-4">
        <div className="mb-2 text-stone-700 dark:text-stone-300 underline underline-offset-2 decoration-amber-500 decoration-2">
          Replace ...
        </div>
        <SearchMenu
          limit={100}
          key="first-search"
          options={allOptions}
          search={tagOptionSearch.search}
          renderOption={(option, query) =>
            <TagMatchHint name={tagOptionSearch.hint(query, option)}>
              <TagComponent
                key={getTagKey(option.tag)}
                tag={option.tag}
                onClose={() => { }}
                count={option.count}
              />
            </TagMatchHint>

          }
          getOptionKey={(option) => `${option.tag.key}-${option.tag.value}`}
          onSelect={(option) => {
            if (option.tag.key === GROUP_REPLACE_KEY) {
              onReplaceGroup?.(option.tag.value);
              return;
            }
            setSelectedTagWithCount(option);
          }}
          empty={<div className="text-stone-500 text-center w-full">No tags found</div>}
          autoFocus
        />
      </div>
    );
  }

  return (
    <div className="p-4">
      <div className="mb-2 flex flex-row items-center justify-between">
        <div>
          <span className="mb-2 text-stone-700 dark:text-stone-300 underline underline-offset-2 decoration-amber-500 decoration-2">Replace </span>
          <TagComponent
            key={getTagKey(selectedTagWithCount.tag)}
            tag={selectedTagWithCount.tag}
            onClose={() => { }}
            count={selectedTagWithCount.count}
          />
          <span className="mb-2 text-stone-700 dark:text-stone-300 underline underline-offset-2 decoration-amber-500 decoration-2"> with ...</span>
        </div>
        <Button
          mode="text"
          variant="warning"
          onClick={() => {
            setSelectedTagWithCount(null);
          }}
        >
          <BackIcon className="w-5 h-5" />
        </Button>
      </div>
      <TagSearchBar
        placeholder="Search or create tag..."
        onSelect={(newTag) => {
          onReplaceTag(
            selectedTagWithCount.tag,
            newTag
          );
          setSelectedTagWithCount(null);
        }}
        autoFocus
      />
    </div>
  );
}


export function TagAddToTaggedPanel({
  taskTags,
  onAddTag,
}: {
  taskTags: { tag: Tag; count: number }[];
  onAddTag: (filterTag: Tag, newTag: Tag) => void;
}) {
  const tagOptionSearch = useTagOptionSearch<{ tag: Tag; count: number }>();
  const [selectedTagWithCount, setSelectedTagWithCount] = useState<{ tag: Tag; count: number } | null>(null);

  if (selectedTagWithCount === null) {
    return (
      <div className="p-4">
        <div className="mb-2 text-stone-700 dark:text-stone-300 underline underline-offset-2 decoration-amber-500 decoration-2">
          Add tag to sound events with ...
        </div>
        <SearchMenu
          limit={100}
          key="add-to-tagged-first"
          options={taskTags}
          search={tagOptionSearch.search}
          renderOption={(option, query) =>
            <TagMatchHint name={tagOptionSearch.hint(query, option)}>
              <TagComponent
                key={getTagKey(option.tag)}
                tag={option.tag}
                onClose={() => { }}
                count={option.count}
              />
            </TagMatchHint>
          }
          getOptionKey={(option) => `${option.tag.key}-${option.tag.value}`}
          onSelect={(option) => setSelectedTagWithCount(option)}
          empty={<div className="text-stone-500 text-center w-full">No tags found</div>}
          autoFocus
        />
      </div>
    );
  }

  return (
    <div className="p-4">
      <div className="mb-2 flex flex-row items-center justify-between">
        <div>
          <span className="mb-2 text-stone-700 dark:text-stone-300 underline underline-offset-2 decoration-amber-500 decoration-2">
            Add tag to events with{" "}
          </span>
          <TagComponent
            key={getTagKey(selectedTagWithCount.tag)}
            tag={selectedTagWithCount.tag}
            onClose={() => { }}
            count={selectedTagWithCount.count}
          />
        </div>
        <Button
          mode="text"
          variant="warning"
          onClick={() => {
            setSelectedTagWithCount(null);
          }}
        >
          <BackIcon className="w-5 h-5" />
        </Button>
      </div>
      <TagSearchBar
        placeholder="Search tag to add..."
        onSelect={(newTag) => {
          onAddTag(selectedTagWithCount.tag, newTag);
          setSelectedTagWithCount(null);
        }}
        autoFocus
      />
    </div>
  );
}

export function TagDeleteSoundEventsPanel({
  taskTags,
  onDeleteSoundEvents,
}: {
  taskTags: { tag: Tag; count: number }[];
  onDeleteSoundEvents: (tag: Tag, count: number) => void;
}) {
  const tagOptionSearch = useTagOptionSearch<{ tag: Tag; count: number }>();
  return (
    <div className="p-4">
      <div className="mb-2 text-stone-700 dark:text-stone-300 underline underline-offset-2 decoration-red-500 decoration-2">
        Delete sound events tagged only with ...
      </div>
      <SearchMenu
        limit={100}
        key="delete-sound-events"
        options={taskTags}
        search={tagOptionSearch.search}
        renderOption={(option, query) =>
          <TagMatchHint name={tagOptionSearch.hint(query, option)}>
            <TagComponent
              key={getTagKey(option.tag)}
              tag={option.tag}
              onClose={() => { }}
              count={option.count}
            />
          </TagMatchHint>
        }
        getOptionKey={(option) => `${option.tag.key}-${option.tag.value}`}
        onSelect={(option) => onDeleteSoundEvents(option.tag, option.count)}
        empty={<div className="text-stone-500 text-center w-full">No tags found</div>}
        autoFocus
      />
    </div>
  );
}

function TagAddPanel({
  onReplaceTag,
  title = "Select Tag to add",
  placeholder = "Search tag to add...",
}: {
  onReplaceTag: (oldTag: Tag | null, newTag: Tag) => void;
  title?: string;
  placeholder?: string;
}) {
  return (
    <div className="p-4">
      <div className="mb-2 flex flex-row items-center justify-between">
        <div>
          <span className="mb-2 text-stone-700 dark:text-stone-300 underline underline-offset-2 decoration-amber-500 decoration-2">
            {title}
          </span>
        </div>
      </div>
      <TagSearchBar
        placeholder={placeholder}
        onSelect={(newTag) => {
          onReplaceTag(
            null,
            newTag
          );
        }}
        autoFocus
      />
    </div>
  );
}


/** Every tag of the sound events with how many carry it (hidden tags left out). */
export function countSoundEventTags(
  soundEventAnnotations: SoundEventAnnotation[],
  tagVisibility?: TagVisibilityFilter,
): TagCount[] {
  const tagCounts = new Map<string, TagCount>();
  for (const tag of soundEventAnnotations.flatMap((event) => event.tags || [])) {
    if (!isTagVisible(tag, tagVisibility)) continue;
    const key = `${tag.key}-${tag.value}`;
    const existing = tagCounts.get(key);
    if (existing) existing.count++;
    else tagCounts.set(key, { tag, count: 1 });
  }
  return Array.from(tagCounts.values());
}

/**
 * The "Sound event tags" card of the annotate view in one line, for the full
 * page view: every tag with its count, scrolling sideways when there are many.
 * The x on a tag removes it, as on the card.
 */
export function SoundEventTagStrip({
  soundEventAnnotations,
  tagVisibility,
  onRemoveTag,
}: {
  soundEventAnnotations: SoundEventAnnotation[];
  tagVisibility?: TagVisibilityFilter;
  onRemoveTag?: (tag: Tag) => void;
}) {
  const tagsWithCount = useMemo(
    () => countSoundEventTags(soundEventAnnotations, tagVisibility),
    [soundEventAnnotations, tagVisibility],
  );
  return (
    <div
      aria-label="Sound event tags"
      className="flex min-w-0 shrink-0 items-center gap-2 rounded-md border border-stone-200 bg-stone-50 px-2 py-1 dark:border-stone-700 dark:bg-stone-800"
    >
      <TagsIcon className="h-4 w-4 shrink-0 text-stone-500" aria-hidden />
      {tagsWithCount.length === 0 ? (
        <span className="text-xs text-stone-500">No sound event tags</span>
      ) : (
        <div className="flex min-w-0 flex-1 flex-nowrap items-center gap-1 overflow-x-auto">
          {tagsWithCount.map(({ tag, count }) => (
            <TagComponent
              key={getTagKey(tag)}
              tag={tag}
              count={count}
              compact
              className="shrink-0"
              onClose={onRemoveTag ? () => onRemoveTag(tag) : undefined}
            />
          ))}
        </div>
      )}
    </div>
  );
}

/** Tag menu opened by a keyboard shortcut. */
type TagOverlay = "replace" | "add" | "addToTagged" | "addUntagged";

export default function AnnotationTaskTags({
  annotationTask,
  onReplaceTagInSoundEventAnnotations,
  onReplaceGroupInSoundEventAnnotations,
  onAddTagToUntaggedSoundEventAnnotations,
  onAddTagToSoundEventAnnotationsWithTag,
  selectedSoundEventAnnotation,
  selectedSoundEventAnnotations,
  tagVisibility,
  headless = false,
  onDeleteSoundEventsByTag,
  readOnly = false,
}: {
  annotationTask: AnnotationTask;
  onReplaceTagInSoundEventAnnotations?: (oldTag: Tag | null, newTag: Tag | null, selectedSoundEventAnnotation?: SoundEventAnnotation | null) => void;
  onReplaceGroupInSoundEventAnnotations?: (group: string, selectedSoundEventAnnotation?: SoundEventAnnotation | null) => void;
  onAddTagToUntaggedSoundEventAnnotations?: (newTag: Tag) => void;
  onAddTagToSoundEventAnnotationsWithTag?: (filterTag: Tag, newTag: Tag, selectedSoundEventAnnotation?: SoundEventAnnotation | null) => void;
  selectedSoundEventAnnotation?: SoundEventAnnotation | null;
  /** Several selected sound events (Shift + click): tag menus list their tags. */
  selectedSoundEventAnnotations?: SoundEventAnnotation[];
  tagVisibility?: TagVisibilityFilter;
  /** Render no card, only the shortcut-driven popovers (full page view) */
  headless?: boolean;
  /** Open the "delete sound events by tag" picker (Shift + d) */
  onDeleteSoundEventsByTag?: () => void;
  /** Only list the tags (a past step of the edit history): no actions, no shortcuts. */
  readOnly?: boolean;
}) {

  /**
   * Opened from a keyboard shortcut: the tag bar is often below the visible
   * page, so the menu opens centred above the spectrogram (like delete and
   * cycle tag). A click on a tag bar button keeps the menu at the button.
   */
  const [overlay, setOverlay] = useState<TagOverlay | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const handleKeyPress = (event: KeyboardEvent) => {
      if (
        event.target instanceof HTMLInputElement ||
        event.target instanceof HTMLTextAreaElement
      ) {
        return;
      }

      if (readOnly) return;
      const key = event.key.toLowerCase();

      // Several copies are mounted (one per layout, hidden with CSS); only
      // the one on screen (or the full page one) handles the shortcuts.
      if (!headless && (rootRef.current?.getClientRects().length ?? 0) === 0) return;

      let next: TagOverlay | null = null;
      if (key === REPLACE_TAG_SHORTCUT && !event.metaKey) next = "replace";
      else if (key === ADD_UNTAGGED_TAG_SHORTCUT && event.shiftKey && !event.metaKey) next = "addUntagged";
      else if (key === ADD_TO_TAGGED_TAG_SHORTCUT && !event.metaKey && !event.shiftKey) next = "addToTagged";
      else if (key === ADD_TAG_SHORTCUT && !event.metaKey && !event.shiftKey) next = "add";
      if (next == null) return;

      event.preventDefault();
      event.stopPropagation();
      setOverlay(next);
    };
    // Add event listener to document
    document.addEventListener('keydown', handleKeyPress);

    // Cleanup
    return () => {
      document.removeEventListener('keydown', handleKeyPress);
    };
  }, [headless, readOnly]);

  // Esc closes the overlay only (captured: it must not also deselect the event).
  useEffect(() => {
    if (overlay == null) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      setOverlay(null);
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [overlay]);

  // This always shows all tags in the task
  const tagsWithCount = useMemo(
    () => countSoundEventTags(annotationTask.sound_event_annotations ?? [], tagVisibility),
    [annotationTask, tagVisibility],
  );

  // This shows tags for the popover menus - either all tags or just selected annotation tags
  const popoverTagsWithCount = useMemo(() => {
    if (!annotationTask.sound_event_annotations) return [];

    const relevantSoundEvents = selectedSoundEventAnnotations?.length
      ? selectedSoundEventAnnotations
      : selectedSoundEventAnnotation
        ? [selectedSoundEventAnnotation]
        : annotationTask.sound_event_annotations;

    const allTags = relevantSoundEvents.flatMap(event => event.tags || []);
    const tagCounts = new Map<string, TagCount>();

    allTags.forEach(tag => {
      const key = `${tag.key}-${tag.value}`;
      const existing = tagCounts.get(key);
      if (existing) {
        existing.count++;
      } else {
        tagCounts.set(key, { tag, count: 1 });
      }
    });

    return Array.from(tagCounts.values());
  }, [annotationTask, selectedSoundEventAnnotation, selectedSoundEventAnnotations]);

  const handleTagReplaceRemove = useCallback(
    async (oldTag: Tag | null, newTag: Tag | null) => {
      await onReplaceTagInSoundEventAnnotations?.(oldTag, newTag, selectedSoundEventAnnotation);
    },
    [onReplaceTagInSoundEventAnnotations, selectedSoundEventAnnotation]
  );

  // Hover hints open from their button's right edge towards the page, never
  // past its right edge: an overflowing hint (Add untagged, right-most in the
  // side column) toggled a horizontal scrollbar on hover and the page jumped.
  const actions = (
    // Wraps in the side column instead of overflowing the card.
    <div className="-ml-2.5 flex min-w-0 flex-wrap items-center gap-x-1">
      <Popover as="div" className="relative inline-block text-left">
        {({ open, close }) => {
          return (
            <>
              <div className="group relative">
                <PopoverButton as="div"
                  className={`
          inline-flex items-center justify-center text-sm font-medium
          text-info-600 hover:text-info-700
        `}
                >
                  <Button
                    mode="text"
                    variant="info"
                    type="button"
                    autoFocus={false}
                  >
                    Replace
                  </Button>
                </PopoverButton>
                <div
                  className="
                  opacity-0 scale-95 group-hover:opacity-100 group-hover:scale-100
                  transition duration-100 ease-out
                  pointer-events-none
                  absolute top-full right-0 mt-2 
                  rounded p-2 shadow-lg 
                  bg-stone-50 dark:bg-stone-700 
                  text-stone-600 dark:text-stone-400 
                  text-sm
                  z-50 whitespace-nowrap
                "
                >
                  <div className="inline-flex gap-2 items-center">
                    Replace Tags in Task
                    <div className="text-xs">
                      <KeyboardKey code={REPLACE_TAG_SHORTCUT} />
                    </div>
                  </div>
                </div>
              </div>
              <PopoverPanel
                unmount
                onMouseDown={(e) => e.preventDefault()}
                className="visible absolute right-0 mt-2 w-96 divide-y divide-stone-100 rounded-md bg-stone-50 dark:bg-stone-700 border border-stone-200 dark:border-stone-500 shadow-md dark:shadow-stone-800 ring-1 ring-stone-900 ring-opacity-5 focus:outline-none z-50 origin-top-right transition transform data-[closed]:scale-95 data-[closed]:opacity-0 data-[enter]:duration-100 data-[leave]:duration-75 data-[enter]:ease-out data-[leave]:ease-in"
              >
                <TagReplacePanel
                  taskTags={popoverTagsWithCount}
                  onReplaceTag={async (oldTag, newTag) => {
                    close();
                    await handleTagReplaceRemove(oldTag, newTag);
                  }}
                  onReplaceGroup={
                    onReplaceGroupInSoundEventAnnotations
                      ? async (group) => {
                          close();
                          await onReplaceGroupInSoundEventAnnotations(group, selectedSoundEventAnnotation);
                        }
                      : undefined
                  }
                />
              </PopoverPanel>
            </>
          );
        }}
      </Popover>
      <Popover as="div" className="relative inline-block text-left">
        {({ open, close }) => {
          return (
            <>
              <div className="group relative">
                <PopoverButton as="div"
                  className={`
          inline-flex items-center justify-center text-sm font-medium
          text-info-600 hover:text-info-700
        `}
                >
                  <Button
                    mode="text"
                    variant="info"
                    type="button"
                    autoFocus={false}
                  >
                    Add
                  </Button>
                </PopoverButton>
                <div
                  className="
          opacity-0 scale-95 group-hover:opacity-100 group-hover:scale-100
          transition duration-100 ease-out
          pointer-events-none
          absolute top-full right-0 mt-2 
          rounded p-2 shadow-lg 
          bg-stone-50 dark:bg-stone-700 
          text-stone-600 dark:text-stone-400 
          text-sm
          z-50 whitespace-nowrap
        "
                >
                  <div className="inline-flex gap-2 items-center">
                    Add Tags to all Sound Event Annotations
                    <div className="text-xs">
                      <KeyboardKey code={ADD_TAG_SHORTCUT} />
                    </div>
                  </div>
                </div>
              </div>
              <PopoverPanel
                unmount
                onMouseDown={(e) => e.preventDefault()}
                className="visible absolute right-0 mt-2 w-96 divide-y divide-stone-100 rounded-md bg-stone-50 dark:bg-stone-700 border border-stone-200 dark:border-stone-500 shadow-md dark:shadow-stone-800 ring-1 ring-stone-900 ring-opacity-5 z-50 origin-top-right transition transform data-[closed]:scale-95 data-[closed]:opacity-0 data-[enter]:duration-100 data-[leave]:duration-75 data-[enter]:ease-out data-[leave]:ease-in"
              >
                <TagAddPanel
                  onReplaceTag={async (_, newTag) => {
                    close();
                    await handleTagReplaceRemove(null, newTag);
                  }}
                />
              </PopoverPanel>
            </>
          );
        }}
      </Popover>
      <Popover as="div" className="relative inline-block text-left">
        {({ close }) => {
          return (
            <>
              <div className="group relative">
                <PopoverButton as="div"
                  className={`
          inline-flex items-center justify-center text-sm font-medium
          text-info-600 hover:text-info-700
        `}
                >
                  <Button
                    mode="text"
                    variant="info"
                    type="button"
                    autoFocus={false}
                  >
                    Add to tagged
                  </Button>
                </PopoverButton>
                <div
                  className="
          opacity-0 scale-95 group-hover:opacity-100 group-hover:scale-100
          transition duration-100 ease-out
          pointer-events-none
          absolute top-full right-0 mt-2 
          rounded p-2 shadow-lg 
          bg-stone-50 dark:bg-stone-700 
          text-stone-600 dark:text-stone-400 
          text-sm
          z-50 whitespace-nowrap
        "
                >
                  <div className="inline-flex gap-2 items-center">
                    Add tag to sound events that already have a specific tag
                    <div className="text-xs">
                      <KeyboardKey code={ADD_TO_TAGGED_TAG_SHORTCUT} />
                    </div>
                  </div>
                </div>
              </div>
              <PopoverPanel
                unmount
                onMouseDown={(e) => e.preventDefault()}
                className="visible absolute right-0 mt-2 w-96 divide-y divide-stone-100 rounded-md bg-stone-50 dark:bg-stone-700 border border-stone-200 dark:border-stone-500 shadow-md dark:shadow-stone-800 ring-1 ring-stone-900 ring-opacity-5 z-50 origin-top-right transition transform data-[closed]:scale-95 data-[closed]:opacity-0 data-[enter]:duration-100 data-[leave]:duration-75 data-[enter]:ease-out data-[leave]:ease-in"
              >
                <TagAddToTaggedPanel
                  taskTags={popoverTagsWithCount}
                  onAddTag={async (filterTag, newTag) => {
                    close();
                    await onAddTagToSoundEventAnnotationsWithTag?.(
                      filterTag,
                      newTag,
                      selectedSoundEventAnnotation,
                    );
                  }}
                />
              </PopoverPanel>
            </>
          );
        }}
      </Popover>
      <Popover as="div" className="relative inline-block text-left">
        {({ close }) => {
          return (
            <>
              <div className="group relative">
                <PopoverButton as="div"
                  className={`
          inline-flex items-center justify-center text-sm font-medium
          text-info-600 hover:text-info-700
        `}
                >
                  <Button
                    mode="text"
                    variant="info"
                    type="button"
                    autoFocus={false}
                  >
                    Add untagged
                  </Button>
                </PopoverButton>
                <div
                  className="
          opacity-0 scale-95 group-hover:opacity-100 group-hover:scale-100
          transition duration-100 ease-out
          pointer-events-none
          absolute top-full right-0 mt-2 
          rounded p-2 shadow-lg 
          bg-stone-50 dark:bg-stone-700 
          text-stone-600 dark:text-stone-400 
          text-sm
          z-50 whitespace-nowrap
        "
                >
                  <div className="inline-flex gap-2 items-center">
                    Add tag to untagged sound event annotations
                    <div className="text-xs">
                      <KeyboardKey code={`${getSpecialKeyLabel("Shift")} ${ADD_UNTAGGED_TAG_SHORTCUT}`} />
                    </div>
                  </div>
                </div>
              </div>
              <PopoverPanel
                unmount
                onMouseDown={(e) => e.preventDefault()}
                className="visible absolute right-0 mt-2 w-96 divide-y divide-stone-100 rounded-md bg-stone-50 dark:bg-stone-700 border border-stone-200 dark:border-stone-500 shadow-md dark:shadow-stone-800 ring-1 ring-stone-900 ring-opacity-5 z-50 origin-top-right transition transform data-[closed]:scale-95 data-[closed]:opacity-0 data-[enter]:duration-100 data-[leave]:duration-75 data-[enter]:ease-out data-[leave]:ease-in"
              >
                <TagAddPanel
                  title="Select tag to add to untagged sound events"
                  placeholder="Search tag to add..."
                  onReplaceTag={async (_, newTag) => {
                    close();
                    await onAddTagToUntaggedSoundEventAnnotations?.(newTag);
                  }}
                />
              </PopoverPanel>
            </>
          );
        }}
      </Popover>
      {onDeleteSoundEventsByTag && (
        <div className="group relative">
          <Button
            mode="text"
            variant="danger"
            type="button"
            autoFocus={false}
            // Don't keep the focus: a focused button blocks the shortcuts
            onMouseDown={(event) => event.preventDefault()}
            onClick={onDeleteSoundEventsByTag}
          >
            Delete events
          </Button>
          <div
            className="
          opacity-0 scale-95 group-hover:opacity-100 group-hover:scale-100
          transition duration-100 ease-out
          pointer-events-none
          absolute top-full right-0 mt-2
          rounded p-2 shadow-lg
          bg-stone-50 dark:bg-stone-700
          text-stone-600 dark:text-stone-400
          text-sm
          z-50 whitespace-nowrap
        "
          >
            <div className="inline-flex gap-2 items-center">
              Delete sound events tagged only with a tag
              <div className="text-xs">
                <KeyboardKey code={`${getSpecialKeyLabel("Shift")} d`} />
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );


  const overlayPanel =
    overlay == null ? null : (
      <div
        className="fixed inset-0 z-50 flex items-center justify-center bg-stone-900/20"
        onMouseDown={(e) => {
          if (e.target === e.currentTarget) setOverlay(null);
        }}
      >
        <div
          role="dialog"
          aria-label="Sound event tags"
          className="w-96 divide-y divide-stone-100 rounded-md border border-stone-200 bg-stone-50 shadow-md ring-1 ring-stone-900 ring-opacity-5 dark:border-stone-500 dark:bg-stone-700 dark:shadow-stone-800"
        >
          {overlay === "replace" && (
            <TagReplacePanel
              taskTags={popoverTagsWithCount}
              onReplaceTag={async (oldTag, newTag) => {
                setOverlay(null);
                await handleTagReplaceRemove(oldTag, newTag);
              }}
              onReplaceGroup={
                onReplaceGroupInSoundEventAnnotations
                  ? async (group) => {
                      setOverlay(null);
                      await onReplaceGroupInSoundEventAnnotations(group, selectedSoundEventAnnotation);
                    }
                  : undefined
              }
            />
          )}
          {overlay === "add" && (
            <TagAddPanel
              onReplaceTag={async (_, newTag) => {
                setOverlay(null);
                await handleTagReplaceRemove(null, newTag);
              }}
            />
          )}
          {overlay === "addToTagged" && (
            <TagAddToTaggedPanel
              taskTags={popoverTagsWithCount}
              onAddTag={async (filterTag, newTag) => {
                setOverlay(null);
                await onAddTagToSoundEventAnnotationsWithTag?.(filterTag, newTag, selectedSoundEventAnnotation);
              }}
            />
          )}
          {overlay === "addUntagged" && (
            <TagAddPanel
              title="Select tag to add to untagged sound events"
              placeholder="Search tag to add..."
              onReplaceTag={async (_, newTag) => {
                setOverlay(null);
                await onAddTagToUntaggedSoundEventAnnotations?.(newTag);
              }}
            />
          )}
        </div>
      </div>
    );
  const overlayPortal =
    overlayPanel != null && typeof document !== "undefined" ? createPortal(overlayPanel, document.body) : null;

  // Full page view: the card is gone but its shortcuts must keep working, so
  // only the action row stays mounted, invisible and out of the way. Its
  // popovers opt back into visibility and open from the top right corner.
  if (headless) {
    return (
      <div ref={rootRef} className="fixed right-4 top-4 z-50 h-0 w-0">
        <div className="invisible absolute right-0 top-0">{actions}</div>
        {overlayPortal}
      </div>
    );
  }

  return (
    <div ref={rootRef} className="min-w-0 max-w-full">
    {overlayPortal}
    <Card className="min-w-0 max-w-full gap-2 p-3">
      <div className="flex min-w-0 flex-col">
        <H4 className="flex items-center gap-1.5 text-sm">
          <TagsIcon className="h-4 w-4 shrink-0" />
          Sound event tags
          {readOnly && <span className="font-normal text-amber-700 dark:text-amber-400">· at the step shown</span>}
        </H4>
        {!readOnly && actions}
      </div>
      <div className="flex min-w-0 flex-row flex-wrap items-center gap-1">
        {tagsWithCount.map(({ tag, count }) => (
          <TagComponent
            key={getTagKey(tag)}
            tag={tag}
            onClose={readOnly ? undefined : () => handleTagReplaceRemove(tag, null)}
            count={count}
          />
        ))}
        {tagsWithCount.length === 0 && <NoTags />}
      </div>
    </Card>
    </div>
  );
}