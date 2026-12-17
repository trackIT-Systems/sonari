# Sonari: model labels per stage

Design for model labels per stage, revisions and passes in Sonari's database (backend#46,
sonari#149). The section numbers 8.x are kept because tickets and the wiki link to them.

## 8. Model labels per stage (sonari#149)

Status: design, decided on the Sonari side 2026-12-14 and revised the same day after review
(§8.0). Waiting for the ecohub side (ecohub#380) to agree · Spec: backend#46 (D9, S0-b,
S0-c, S0-p, S0-q), wiki "Data contracts" §5 · Implemented by: sonari#150 (migration),
sonari#151 (label resolution), sonari#154 (reset), sonari#155/#156 (species codes),
ecohub#380 (first write), ecohub#383/#385 (revisions).

### 8.0 What changes

Today every box has one model label, from the detector. With `pipeline` bundles ecohub
writes up to three per box: detector, species list and passes. Every event of the new
model gets a species and a `type:` tag (S0-q). A human label wins over every stage (D9).
The current schema can't hold this:
- The unique constraint `(sound_event_annotation_id, tag_id, created_by_id)` rejects
  the same species from two stages, e.g. detector and species list both saying `Mdau`.
- Confidence lives in features named after the tag value
  (`detection_confidence:<species>`), so there is one confidence per tag, not per stage.
- Nothing records which run or re-apply produced a label.
- Nothing identifies a box across writes, so a re-apply can't find the event it labelled.

**Revisions in three decisions.** A revision recomputes the species-list and pass labels of
boxes that already exist; the boxes and their detector labels never change. Three
decisions settle how it meets user edits:
1. **A revision updates every event whose box is unchanged.** Tag edits and × don't stop
   updates. Moving or resizing a box makes it the user's: revisions no longer find it
   (§8.7, §8.8).
2. **A revision overwrites the model's species-list and pass labels.** Earlier model output
   isn't kept (§8.7).
3. **× on a model label leaves a rejection**, so a later revision can't bring the label
   back (§8.8).

The first version of this design let revisions update only events no user had touched. Any
edit, even an unrelated tag, then froze an event's labels for good. Decision 1 replaces
that rule.

**Accepted gaps** of decision 2, both limited to moved boxes and to events a re-import left
behind (§8.7):
- After a reset, a moved box shows the model labels it had when it was moved, until the
  next revision (§8.9).
- Correction stats compare such events against the revision they last received, not the
  run's latest (§8.10).

### 8.1 Terms

| Term | Meaning |
|---|---|
| model user | `yolobat`, `birdedge` or `anuravox`, created by migration `842d7a951667`. ecohub writes every model label as one of them (every yolobat variant as `yolobat`). |
| model link | a tag link whose `created_by_id` is a model user |
| human link | a tag link by any other user, `source_class` `human` or `rejected` |
| rejection | a human link with `source_class = rejected`: the user rejected this tag on this event (§8.8) |
| stage | `detector`, `species_list` or `passes` |
| model-owned event | a live event whose `created_by_id` is a model user |
| box | an event written by a model with a box index: `detector_user_id`, `detector_run_id` and `detector_box_index` are set (§8.2) |
| revision | one write of model labels by ecohub into a run: the first write (`analyze`), a re-apply after a species list change, or a patch bundle |

Sonari gets one constant, `MODEL_USERNAMES = {"yolobat", "birdedge", "anuravox"}`. It
replaces `ML_CONFIDENCE_USERNAMES` (which lacks `anuravox`) and the literal `"birdedge"` /
`"yolobat"` checks that mean "is a model". There's no column on `user`: a new model needs
a Sonari migration for its user anyway, and that migration updates the constant too.

### 8.2 Schema (sonari#150)

One migration, in the same release as the tag code migration (sonari#156, S0-c):

```sql
CREATE TABLE postprocess_revision (
  id                 serial PRIMARY KEY,
  ecohub_run_id      int NOT NULL,         -- ecohub ProcessorRun.id
  ecohub_revision_id int,                  -- ecohub PostprocessRevision.id (ecohub#383) whose species list
                                           -- the write used; NULL = the run's list before any revision
  trigger            varchar(16) NOT NULL, -- analyze | user | import | bundle; the revision's trigger:
                                           -- analyze only with ecohub_revision_id NULL
  detail             text,                 -- e.g. bundle version, who changed the species list
  created_on         timestamptz NOT NULL
);
-- one row per run and revision, a NULL revision counting as one value
CREATE UNIQUE INDEX uq_postprocess_revision
  ON postprocess_revision (ecohub_run_id, COALESCE(ecohub_revision_id, -1));

ALTER TABLE sound_event_annotation
  ADD COLUMN detector_user_id   uuid,  -- model user that wrote the box; never changes, unlike created_by_id
  ADD COLUMN detector_run_id    int,   -- ecohub ProcessorRun.id of the first write that made the box
  ADD COLUMN detector_box_index int;   -- index of the box in the detector stage of its file (sonarix#61);
                                       -- NULL once a user moves the box (§8.8)

ALTER TABLE sound_event_annotation_tag
  ADD COLUMN source_class            varchar(16), -- detector | species_list | passes | human | rejected; NULL: see §8.3
  ADD COLUMN confidence              float8,
  ADD COLUMN postprocess_revision_id int;         -- FK to postprocess_revision(id)

ALTER TABLE annotation_project
  ADD COLUMN default_stage varchar(16) NOT NULL DEFAULT 'passes';         -- detector | species_list | passes

ALTER TABLE "user"
  ADD COLUMN species_display varchar(16) NOT NULL DEFAULT 'scientific';   -- code | scientific | de | en
```

**Without long locks:**
- Nullable columns and columns with a constant default don't rewrite the table.
- The `CHECK` constraints on the value lists and the foreign keys on
  `postprocess_revision_id` and `detector_user_id` are added `NOT VALID`, then validated in
  a second statement, which doesn't block writes.
- `ecohub_run_id`, `ecohub_revision_id` and `detector_run_id` are plain integers without a foreign key:
  ecohub's tables live in another database. This assumes one ecohub host writes into each
  Sonari database.
- `postprocess_revision_id` gets no index: revisions are never deleted.

**Box index**, for revisions to find their events (§8.7):
```sql
CREATE UNIQUE INDEX CONCURRENTLY uq_sound_event_annotation_box
  ON sound_event_annotation (annotation_task_id, detector_user_id, detector_box_index)
  WHERE superseded_on IS NULL AND detector_box_index IS NOT NULL;
```
Versions (`superseded_on` set) and events without a box index stay out of it. The run isn't
part of the index: a first write clears the indexes of older boxes in the task (§8.7).

**Unique index on links**, replacing `uq_sound_event_annotation_tag_sound_event_annotation_id`:
1. Delete the links the new index would reject: links without an author (`created_by_id`
   NULL, from old imports) that repeat an (event, tag). The oldest of each stays. This comes
   first because a failed `CONCURRENTLY` build leaves an invalid index behind.
2. Outside a transaction (Alembic `autocommit_block`):
   ```sql
   CREATE UNIQUE INDEX CONCURRENTLY uq_sound_event_annotation_tag_stage
     ON sound_event_annotation_tag (sound_event_annotation_id, tag_id,
       COALESCE(created_by_id, '00000000-0000-0000-0000-000000000000'), COALESCE(source_class, ''));
   ```
3. Drop the old constraint (short lock). The new index starts with
   `sound_event_annotation_id`, so it serves lookups by event as the old one did.

NULLs count as one value in both new unique indexes, through `COALESCE`. Sonari's
production database runs PostgreSQL 13, and `NULLS NOT DISTINCT` needs 15. The same
expressions work on SQLite. A writer that uses `ON CONFLICT` on `postprocess_revision`
names the expression: `ON CONFLICT (ecohub_run_id, COALESCE(ecohub_revision_id, -1))`.
Nothing uses `ON CONFLICT` on the link table (ecohub's writers checked at ecohub
f7ba390f).

**Versions** copy the three new event columns and the three new link columns. `capture` and
`save` in [services/sound_event_history.py](../back/src/sonari/services/sound_event_history.py)
read and insert them with the other columns. Reset reads them back (§8.9).

### 8.3 NULL `source_class`

NULL means `detector` when the link's author is a model user, and `human` otherwise.
There's no backfill. Every read goes through the resolver from sonari#151, which applies
this rule in one place.

### 8.4 Confidence

- Every model link carries its own confidence: species and `type:` links alike, and per
  stage, so detector and species list keep separate values.
- Which confidence: a detector species link `max(scores)`, a species-list link the
  reassigned probability, the pass label (a species link with `source_class = passes`) the
  pass's `label_prob`, a `type:` link `call_type_prob`. `pass:` and `pass_state:` links get
  NULL.
- New writes (ecohub#380) no longer create `detection_confidence:*` /
  `species_confidence:*` features. Old rows keep theirs; there's no backfill.
- Readers take the link's confidence and fall back to the features for old rows
  ([services/confidence.py](../back/src/sonari/services/confidence.py)):
  - confidence and median filters ([filters/annotation_tasks.py](../back/src/sonari/filters/annotation_tasks.py))
    and tag stats ([api/annotation_tasks.py](../back/src/sonari/api/annotation_tasks.py)): the
    confidence of each link that shows in the stage. The features are outer-joined only
    for links without a confidence of their own (`link_confidence`);
  - event payloads: `tag_confidences` (key, value, confidence) for the shown links that
    carry one; the details panel shows them per tag, else the features as before;
  - history: a version tag's confidence is its link's, else `confidence_for` on the
    features;
  - exports (dump, MultiBase, ProBat): the two columns of before map onto the stages,
    `detection_confidence` the detector stage and `species_confidence` the species-list
    stage. ProBat takes a tag's highest link confidence;
  - prediction stats: an event with a model link of a stage is a prediction, also without
    features. Tags compare in one stage (the request's, else the project default) as the
    resolver shows them, human labels winning per key;
  - bulk tag replace and the edit hook keep deleting old confidence features as before;
    model links keep their confidence. Prediction corrections read GUANO files, not the
    database.

### 8.5 Passes

- A pass is written as tags `pass:<id>` and `pass_state:<state>`, by the model user with
  `source_class = passes`. A box in a `*_unassigned` state has no pass id (`pass.id` is
  `null` in sonarix#61): it gets only `pass_state:<state>`.
- The pass label is a species link with `source_class = passes`.
- Pass ids are unique within a recording and one revision only: yolobat may number the
  passes of the next revision differently. A moved box keeps the `pass:` link of an older
  revision, so `front/src/utils/passes.ts` groups by `(pass id, postprocess_revision_id)`
  of the `pass:` link. Two revisions' `p1` never mix. The API serves the revision id with
  each label (§8.10).
- The `pass_state` values come from yolobat (yolobat#7/#8). Sonari stores them as they are
  and doesn't validate them.
- No pass entity yet; it comes with the new layout.

### 8.6 Default stage and which labels show

- `annotation_project.default_stage`, default `passes`. Only Sonari sets it, in the project
  settings, through the endpoint from sonari#151. ecohub never writes it.
- The stage chosen in a task is view state.

The resolver (sonari#151) decides per event, in this order:
1. **Rejections** hide the model links of their tag, in every stage.
2. **Human labels** win per key over every stage, as before.
3. **Model labels** of the chosen stage show otherwise. Each stage holds one set of model
   links per event, the latest the event received.
4. When an event has no label in the chosen stage, the resolver falls back: passes, then
   species list (marked "no pass"), then detector.

Implementation (sonari#151, [services/label_resolution.py](../back/src/sonari/services/label_resolution.py)):
- The fallback works per key: in stage `passes`, a box with a pass label but only a
  detector `type:` shows both. Rejected links don't block it: rejecting the pass label
  shows the species-list label.
- Read endpoints take an optional `stage` (task list, index, nights, stats, task detail,
  sound event list and detail, tags, project species counts); without it the project's
  default applies. Event payloads carry `tags` as resolved and `no_pass`. Writes that
  return events or tasks (tag and note edits, geometry) resolve their response the same
  way.
- `PATCH /annotation_projects/detail/` sets `default_stage`.
- Stage switch (sonari#152): event payloads carry `tag_sources`, per shown tag its stage
  and two markers: `differs_from_detector` (a species-list or pass label that isn't the
  key's detector label) and `overrides_model` (a human label that hides a model label of
  its key). The project detail endpoints set `has_stages` when an event with a box index
  carries a species-list or pass label; the frontend shows the switch only then. The
  chosen stage is view state: the project page keeps it per browser tab and a request
  interceptor sends it as `stage`.
- Two SQL forms of one rule, both checked against the Python form: per-link lookups for
  the per-task tag filters (they stop at the first match), window functions over a task
  or project scope for counts, statistics and payloads.
- **JIT off for the tag filters only.** The per-link lookups make PostgreSQL estimate a tag
  filter at millions of cost units, so it compiled them with JIT: 250–400 ms for a query
  that runs in 25–45 ms. A session hook (`_without_jit` in `label_resolution.py`) runs
  each statement that contains the per-link subquery with `SET LOCAL jit = off` and
  resets it right after; every other query keeps the server's JIT setting. If other
  queries show the same problem, turning JIT off for all of Sonari's connections
  (`server_settings` in `create_async_db_engine`) is the broader fix.

### 8.7 Write strategy

**Box index.** At the first write, every event gets `detector_user_id` (the model user) and
`detector_run_id` (the ecohub run) and `detector_box_index`: the index of its box in the
detector stage of its file, as served by `GET /sonarix/detections/{job_id}`. The index is the
box's position in that stage **before** ecohub filters anything: paths that drop boxes, such
as the threshold filter on cached detections in the dedup path (`enqueue_sonari_refresh` in
ecohub's `dedup.py`), keep the original positions. sonarix#61 aligns a postprocess result's `stage_labels`
with that stage by index, so a revision finds its events by index, not by bounds. For
`pipeline` bundles ecohub writes one event per box and stops merging boxes with identical
coords (`event_specs` in ecohub's `sonari_writer.py`); this is requirement 1 of Data
contracts §5. Bundles without `pipeline` keep merging and leave the index NULL: they get no
revisions.

**First write** (`analyze` job, ecohub#380). Same shape as today's bulk write (backend#30):
0. If the task holds live boxes of the model user from a newer run (`detector_run_id`
   greater than this run), drop the write. In Overwrite Mode every run writes into the same
   Sonari project (`annotation_project_name` leaves the run id out), so a late result of run
   N must not replace run N+1's events.
1. Find or insert the `postprocess_revision` row `(run, revision, trigger)`. `revision` is
   the ecohub revision whose species list the job was submitted with, NULL for the run's
   list before any revision. An analyze job that runs late with a newer list therefore
   belongs to that newer revision, not to `(run, NULL)`. The trigger belongs to the
   revision: `analyze` for `(run, NULL)`, otherwise the revision's own trigger from
   ecohub's `PostprocessRevision`, so a re-apply and a late analyze write of the same
   revision record the same trigger, whichever comes first.
2. Delete the model user's model-owned live events in the task. This is today's ORM delete;
   the hook keeps versions out of it.
3. Set `detector_box_index` to NULL on the model user's surviving (human-owned) live events
   in the task. Their indexes belong to the previous detector stage, and the new boxes
   reuse the index values.
4. Insert one event per box with `detector_user_id`, `detector_run_id`, `detector_box_index` and the links for
   all stages, with `source_class`, `confidence` and `postprocess_revision_id`, and no
   confidence features.
5. The task clone (`_clone_annotations_from_project`) copies the three event columns and
   the three link columns.

Human-owned events survive the delete, as today. The duplicates this can create next to
them stay a known side effect. They keep the labels they had.

**Revision** (re-apply after a species list change or a patch bundle, ecohub#383/#385).
The detector stage doesn't change, so the boxes are those of the first write.
1. Find or insert the `postprocess_revision` row `(run, revision, 'user' | 'import' | 'bundle', detail)`.
   A revision only writes to boxes of its own run (`detector_run_id = :run`): in Overwrite
   Mode a late revision of run N finds none of run N+1's boxes and changes nothing.
2. One transaction per task. Replace the model's species-list and pass links of the
   matched events, `pass:` and `pass_state:` tags included:
   ```sql
   DELETE FROM sound_event_annotation_tag t
   USING sound_event_annotation e
   WHERE t.sound_event_annotation_id = e.id
     AND e.annotation_task_id = :task
     AND e.detector_user_id = :model_user_id
     AND e.detector_run_id = :run
     AND e.detector_box_index = ANY(:box_indexes)
     AND e.superseded_on IS NULL
     AND t.created_by_id = :model_user_id
     AND t.source_class IN ('species_list', 'passes');

   INSERT INTO sound_event_annotation_tag
     (sound_event_annotation_id, tag_id, created_by_id, source_class,
      confidence, postprocess_revision_id, created_on)
   SELECT e.id, l.tag_id, e.detector_user_id, l.source_class, l.confidence, :revision_id, now()
   FROM sound_event_annotation e
   JOIN (VALUES ...) AS l (box_index, tag_id, source_class, confidence)
     ON l.box_index = e.detector_box_index
   WHERE e.annotation_task_id = :task
     AND e.detector_user_id = :model_user_id
     AND e.detector_run_id = :run
     AND e.superseded_on IS NULL;
   ```
   The box index (§8.2) serves the lookup. Moved boxes (index NULL) and boxes whose event
   the user deleted have no row and are skipped. Every statement filters on
   `superseded_on IS NULL`, so versions are never touched.
3. Detector links, human links and rejections aren't touched. Events are neither inserted
   nor deleted. No versions are written (S0-b); the revision id on each link is the record.

**No locks.** Neither side takes `FOR UPDATE`:
- **Tag edit and revision on one event:** they touch different links. `capture()` copies
  the links as they were before the edit, which is what a version holds.
- **Move and revision on one event:** if the revision read the event before the move
  committed, the moved box gets that revision's labels once. Accepted: the next revision
  skips it.
- **Delete and revision on one event:** the revision's insert either doesn't see the row or
  fails on the foreign key. ecohub retries that task's transaction; the delete and insert
  give the same result when repeated.

### 8.8 User edits

- **Adding a label** writes a human link (`source_class = human`). It wins in every stage.
  Adding a tag the event already has as a human link is refused, as today. Adding a tag
  the user rejected earlier deletes the rejection.
- **× on a label:**
  - If the event has model links of that tag, × writes a **rejection**: a link with the
    user, the tag and `source_class = rejected`. It deletes the user's human links of that
    tag. The model links stay. The rejection hides that tag's model links in every stage,
    including links a later revision writes, so a re-apply never brings the label back.
  - If the tag has human links only, × deletes them as today.
  - `pass:` and `pass_state:` tags never get a rejection: × deletes their links as today.
    A pass id holds within one revision only, so a rejection of `pass:p1` would hide the
    next revision's `p1`, which is a different pass.
  - The version is written first, as today. The user then sets the correct label.
- **Moving or resizing a box** sets `detector_box_index` to NULL. The box is the user's from
  then on: revisions no longer find it, and it keeps the model labels it has.
- **Every edit** (geometry, tags, ×) makes the user the owner (`mark_as_edited_by_user`, as
  today). Ownership alone doesn't stop revisions: an event with only tag edits keeps getting
  new model labels. `mark_as_edited_by_user` keeps deleting old confidence features as
  today.

### 8.9 Reset to a point of the history (sonari#154)

The edit history of a task starts with the model stages (Detector, Species list, Bat
passes: the boxes before any edit, with each stage's labels), then one step per edit
session. "Reset to this point" puts the **whole task** back to a step
(`POST /annotation_tasks/detail/restore/`, `services/task_restore.py`):

1. The step is an edit session (`edit_id`), or the import (none). Each event takes its
   state at that step: boxes drawn later are deleted, boxes deleted later come back under
   their id, changed boxes get their geometry, owner, human labels and rejections back.
2. Live model links stay: revisions overwrite them without versions, so the live ones are
   the newest. Only a box moved after the step gets that step's model links back with its
   box index, if both hold:
   - the version's `detector_run_id` equals the newest `detector_run_id` among the model
     user's live events in the task (ecohub run ids only grow), so the index refers to the
     current detector stage;
   - no live event in the task holds that index for the model user.

   Otherwise the box keeps no index and stays out of revisions, e.g. after a re-import gave
   its index to a new box.
3. `stage` sets the stage the task shows (`annotation_task.stage`, NULL for the project's
   default). A model step restores the import with its stage.
4. The restore is an edit session of its own: changed events keep their state before as a
   version with `version_reason = restored`. Ctrl+Z in the annotate view undoes it by
   restoring the step before (the last edit, with the task's stage then); Ctrl+Shift+Z redoes it.
   Undo steps recorded before the restore are dropped.

The per-event "Reset to model label" and its bulk version are gone. Versions with reason
`reset` written before still show in the history.

### 8.10 History and correction stats

- **API:** `SoundEventVersionTag` and the live event's tags get `source_class`,
  `confidence` (link first, then features) and the revision: run id, trigger,
  `created_on`, `detail`.
- **UI** (`AnnotationTaskHistory.tsx`, `soundEventTimeline.ts`):
  - the source of each model label, e.g. "run 812, first analysis", "run 812, re-apply
    after a species list change", "run 812, bundle 2027.1.2";
  - a hint when a label comes from an older revision than the newest one of its run: moved
    boxes, and events a re-import left behind (§8.7);
  - rejections shown as "rejected <tag>", `restored` as "reset to an earlier point", `reset` (older
    versions) as "reset to model label".
- **What the timeline can't show:** revisions overwrite model labels and write no versions
  (S0-b), so the timeline shows only the current model labels. When a user edits, the
  version keeps the model labels of that moment, with their revision.
- **Correction stats** (`prediction_history`):
  - evaluate one stage: the project default, or the `stage` parameter from sonari#151;
  - a prediction is a model link of that stage, or for old rows, as today, a confidence
    feature;
  - a corrected event is one with a version; a rejection counts as a rejected prediction;
  - moved boxes are compared against the revision they last received (accepted gap, §8.0);
  - GUANO isn't read any more (§8.12).

### 8.11 Species codes (S0-p, sonari#155/#156)

- Bat `species:` tags store taxonomy codes (`species:Ppip`). Migration `f3c9a2d7e1b4`
  (sonari#156) converts existing tags with `services/species_codes.py`:
  - a value that names a bat of the catalog (code, scientific, German or English name,
    alias; case-insensitive) gets the code. Misspellings are Sonari-only aliases in
    `catalogs/bats_sonari.json`, which is the fix list;
  - links point to the tag id, so a tag is renamed in place. When two tags end up as one
    code, links move onto one tag, keeping author, `source_class` and confidence, and exact
    duplicates are dropped;
  - acoustic groups: `Myotini` becomes `Myotis`. `Nyctaloid` and `Pipistrelloid` span
    several genera and keep their value, as do `group:` tags;
  - other values stay as they are and are listed in the report (value, links, projects);
  - `sonari-species-codes` prints the same report without writing (the inventory), and
    `--apply` repeats the conversion for names an older ecohub host wrote. Idempotent.
- New tags created through the API with a bat name are stored with the code.
- Each user picks the display in `user.species_display`, default `scientific`, so nobody
  sees a change after the migration. It applies wherever a species is shown: annotation
  view, task table, filters, tag pickers.
- Code to name goes through `catalogs/species.json`, generated from the taxonomy
  (sonari#155). It holds class codes of merged classes too (`Mbart`, `Plecotus`):
  species-list and pass labels can be a class code (S0-l), and display, search and exports
  have to resolve them.
- Exports (ProBat and others) write scientific names through the catalog. The prediction
  corrections map yolobat labels to codes through the catalog (the hand copy of ecohub's
  mapping is gone); stored names and older confidence feature names
  (`detection_confidence:<name>`) count as their code.
- Search, filters and tag pickers accept a code or any name and find the code; aliases
  are not searched. `species` gets `code` and `name_en`, filled by the catalog sync.

### 8.12 GUANO only in the corrections export

Decided 2026-12-14, ticket sonari#158.
- The corrections CSV export reads the history by default and offers the GUANO files as
  an option.
- The correction stats read versions and model links only.
- "Load predictions from GUANO" goes: button, endpoint and background task. A migration
  deletes the existing `guano` versions and the `prediction_backfill` table. They can be
  rebuilt from the GUANO files, which the export reads directly.
- Reset never uses GUANO.

### 8.13 Compatibility with ecohub at its current pin (2026.11.3)

| What today's ecohub does | Against the migrated schema |
|---|---|
| inserts events and tag links without the new columns | `source_class` NULL, read as `detector` (§8.3); `confidence` NULL, readers fall back to the features; no box index, so no revisions, which today's ecohub doesn't run anyway |
| writes confidence features | read as the fallback |
| deletes the detector's events on re-import (ORM) | unchanged; versions stay out of it |
| clones tasks, copying tag links | the new columns aren't copied, so they read as NULL until ecohub#380 |
| never writes the same (event, tag, user) twice; no `ON CONFLICT` | the new unique index doesn't reject anything it writes |
| merges boxes with identical coords | unchanged for bundles without `pipeline` |
| writes scientific names | the sonari#156 migration runs again after ecohub#397 |

**Test for sonari#150.** Run ecohub's batch writer (`sonari_bulk.py`, `sonari_writer.py`)
at the current pin against a migrated copy: a first write, a re-import and a task clone.
Compare the events, tags and features with the same run before the migration.

### 8.14 Deploy order (S1)

1. Sonari with sonari#150 and #156 on every host. Stop ecohub during the migration
   window.
2. ecohub with ecohub#380 and #397, with the `sonari` pin raised.
3. Run the sonari#156 migration again. It's idempotent and picks up names written in
   between.

### 8.15 Not in this design

- Geometry as columns: not needed, revisions match by box index, not by bounds.
- Keeping earlier model output per revision. It would close both accepted gaps (§8.0) at
  the cost of one set of links per box and revision.
- A pass entity, passes across files.
- Duplicates next to human-owned events after a re-import.
