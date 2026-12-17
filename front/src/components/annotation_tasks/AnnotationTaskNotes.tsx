import { useEffect, useMemo, useState } from "react";

import { type NoteCreate } from "@/api/notes";
import Card from "@/components/Card";
import Empty from "@/components/Empty";
import { H4 } from "@/components/Headings";
import { NotesIcon } from "@/components/icons";
import CreateNote from "@/components/notes/CreateNote";
import Feed from "@/components/notes/Feed";

import type { AnnotationTask, Note, User } from "@/types";

function NoNotes() {
  return <Empty padding="p-1">No notes yet</Empty>;
}

export default function AnnotationTaskNotes({
  annotationTask,
  currentUser,
  onCreateNote,
  onUpdateNote,
  onDeleteNote,
}: {
  annotationTask: AnnotationTask;
  currentUser?: User;
  onCreateNote?: (note: NoteCreate) => void;
  onUpdateNote?: (note: Note) => void;
  onDeleteNote?: (note: Note) => void;
}) {
  const notes = useMemo(() => annotationTask.notes || [], [annotationTask]);
  // The list collapses; the note field stays, so `q` and the guided tour still reach it.
  // Open on every task, and again when a note is added.
  const [open, setOpen] = useState(true);
  useEffect(() => setOpen(true), [annotationTask.id, notes.length]);

  return (
    <div>
      <Card className="gap-2 p-3">
        <button
          type="button"
          className="flex items-center justify-between gap-2 text-left"
          onClick={() => setOpen((value) => !value)}
          aria-expanded={open}
        >
          <H4 className="flex items-center gap-1.5 text-sm">
            <NotesIcon className="h-4 w-4 shrink-0" />
            Notes{notes.length > 0 ? ` (${notes.length})` : ""}
          </H4>
          {notes.length > 0 && (
            <span className="text-xs text-stone-500">{open ? "▾ Hide notes" : "▸ Show notes"}</span>
          )}
        </button>
        <CreateNote onCreate={onCreateNote} />
        {open &&
          (notes.length === 0 ? (
            <NoNotes />
          ) : (
            <Feed
              notes={notes}
              currentUser={currentUser}
              onUpdate={onUpdateNote}
              onDelete={onDeleteNote}
            />
          ))}
      </Card>
    </div>
  );
}
