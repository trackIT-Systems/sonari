# Sonari database concept: schema, indexes and Postgres setup

Status: proposal · Scope: Sonari Postgres schema, connection setup, expensive queries · Date: 2026-11-03

## Why

Sonari instances hold up to 1.5 TB of audio and millions of sound events. The audio
lives on disk. The database is a few GB to tens of GB, which is not large for Postgres.
The slowdowns come from five things:

1. Postgres runs with default settings (128 MB shared buffers, 1 GB WAL).
2. Connection pools can request more connections than Postgres allows.
3. Filters parse JSON strings and walk feature rows at query time.
4. Every write has to maintain redundant indexes.
5. Several endpoints aggregate whole projects on every request.

This document proposes a target schema, index set and Postgres setup, and lists the
expensive operations with a fix for each. Most changes are independent and can ship
one at a time (see [Rollout](#6-rollout)).

**Measured vs. inferred.** The only database available for this was the 37 MB dev
instance. Index definitions, column types and data shapes were read from it. Costs are
inferred from query structure, not timed at production size. Before and after each
step, check the effect with `pg_stat_statements` on a production instance.

**Who owns which data.** Sound events, their geometry JSON and their confidence values
come from ecohub's processing. They're written into the Sonari database by
`ecohub/processors/audio/sonari_writer.py`. Changing their format is a contract change
between two projects, so those changes are in a separate, lower-priority section
([§2](#2-data-from-ecohub-lower-priority)). Sections 1, 3, 4 and 5 can be done in Sonari
alone.

Already done:
- On `main`: connection pools are sized per process from the environment (§4.1).
- On `dbperformance` (PR 1 and PR 2):
  - Task stats are now one SQL aggregate instead of a Python loop.
  - The unpaginated task index no longer computes `count(*) OVER ()`.
  - The date + time filter works on Postgres (it called SQLite's `datetime()`).
  - The frontend refetches the task index and stats only when an edit can change them.
- On `dbperformance`: correction stats compare detector predictions from the GUANO
  files with reviewed tasks, without any schema change (§2.3).

---

## 1. Schema changes in Sonari

### 1.1 Recording time as one column

**Today:** `recording.date` and `recording.time` are separate. Date + time filters have to
combine them per row, and sorting by recording time sorts on two columns through a join.

**Proposal:**

```sql
ALTER TABLE recording ADD COLUMN recorded_at timestamp GENERATED ALWAYS AS (date + time) STORED;
CREATE INDEX ix_recording_recorded_at ON recording (recorded_at, id);
```

Tested on Postgres 13. The date range filter and `sort_by=recording_datetime` then use one
indexed column. This replaces `ix_recording_date_time`. Postgres computes the column, so
ecohub's `_patch_recording_metadata`, which sets date and time, needs no change.

The night/day filter (PR 3) adds `is_night` / `is_day` here as well. Those can't be
generated columns because they need `astral`, so the application sets them.

### 1.2 Task status as columns, maintained by a trigger

**Today:** "pending", "verified", "done" etc. are derived per request from
`annotation_status_badge` with `EXISTS` subqueries. That happens in the filters, the
stats, the project species counts and the exports.

**Proposal:** add four flags to `annotation_task`, maintained by a trigger on
`annotation_status_badge`:

```sql
ALTER TABLE annotation_task
  ADD COLUMN is_verified  boolean NOT NULL DEFAULT false,
  ADD COLUMN is_rejected  boolean NOT NULL DEFAULT false,
  ADD COLUMN is_completed boolean NOT NULL DEFAULT false,
  ADD COLUMN is_assigned  boolean NOT NULL DEFAULT false;
-- AFTER INSERT/DELETE/UPDATE trigger on annotation_status_badge recomputes
-- the four flags of the affected task with four EXISTS checks.
CREATE INDEX ix_annotation_task_project_open ON annotation_task (annotation_project_id, id)
  WHERE NOT (is_verified OR is_rejected OR is_completed);
```

- The badge table stays as the per-user history.
- Status filters become column predicates, and stats become a single `GROUP BY`.
- The partial index serves the most common view, "open tasks of a project".
- A trigger rather than application code, because badges are written by the API, the
  bulk actions and potentially other writers. A trigger keeps the flags correct for all
  of them.
- Badge writes are rare (one per user click), so the trigger costs almost nothing.
- ecohub doesn't write badges, so this doesn't touch the import path.

Not proposed: event counters on `annotation_task` (for the `empty` and count filters).
Sound events are written in bulk during ecohub imports, and a row-level trigger there would
slow down the import path. The `EXISTS` checks on
`sound_event_annotation(annotation_task_id)` are index-backed and fine.

### 1.3 Task duration as a column

`annotation_task_feature` holds only one feature, `duration` (1,180 rows on dev), and it's
always `end_time - start_time`. Sonari writes these rows itself
([`_create_task_features`](../back/src/sonari/api/annotation_tasks.py#L948)), not ecohub.

**Done in PR 3:** a generated column `annotation_task.duration` (`end_time - start_time`)
serves `sort_by=duration`. Sonari no longer writes or reads the feature rows. The API still
returns the duration as the task's only feature. The migration deletes the existing rows.

**Drop the table later:** ecohub's pinned Sonari version (`2026.7.1`) still writes a
`duration` row for every new task (`create_many_without_duplicates`). Dropping
`annotation_task_feature` now would make every ecohub import fail, so the table goes in the
release after ecohub raises its pin. The rows written until then are ignored.

### 1.4 Smaller cleanups

- **Timestamp types (decided: no change):** `created_on` is `timestamp without time zone`
  in the database, but the model declares `DateTime(timezone=True)`. The values are in the
  server's local time, not UTC: Postgres converts the UTC timestamps Sonari sends with the
  session time zone (Europe/Berlin on dev). Converting to `timestamptz` would rewrite every
  table with `created_on`, so it stays as it is.
- **ID types:** the IDs are `int4`, which allows about 2.1 billion values. That's enough
  for millions of events, so no change is needed now. If one instance ever approaches
  hundreds of millions of tag links, move `sound_event_annotation_tag.id` and its
  references to `bigint` early, because the migration gets harder as the table grows.
- **`sound_event_annotation.recording_id`** duplicates `annotation_task.recording_id`.
  Keep it, because it lets queries per recording skip the task join, but it shouldn't be
  copied into further tables.

---

## 2. Data from ecohub (lower priority)

These changes touch data that ecohub's processing produces. Do them after §1, §3 and §4,
and only together with the ecohub team.

**Constraints for any change here:**
- ecohub's writer (`sonari_writer._create_event`) builds the geometry JSON and the
  confidence features from detector output, and imports Sonari's own models and schemas.
  A Sonari change that ecohub's writer has to follow needs a matching ecohub release and an
  updated `sonari` dependency in ecohub.
- ecohub's dedup path (`_clone_annotations_from_project`) copies events, tag links and
  feature rows between projects. Any new column holding detector output must be copied
  there as well.
- Older data was imported by earlier versions (sonarix) and doesn't follow ecohub's
  current conventions. For example, 1,114 confidence features on dev have no species
  suffix. Every change has to handle the old shapes as well.

Each subsection starts with a step that works with ecohub's current output unchanged.

### 2.1 Confidence lookups

**Today:** ecohub stores detector confidence as feature rows named
`detection_confidence:<species>`, or `species_confidence:<species>` for BirdEdge
(`sonari_writer.py:1155`). Older imports used the plain names `detection_confidence` /
`species_confidence`. The confidence filter, the median filter and the tag stats all join
event → feature → tag link → tag → user, then pick a feature with
`name LIKE 'detection_confidence%'` (birdedge: `species_confidence%`)
([filters/annotation_tasks.py:781-837](../back/src/sonari/filters/annotation_tasks.py#L781-L837)).

Two problems:
- **Cost:** five joins plus a `LIKE` per candidate event, in the filters that run on the
  largest tables.
- **Correctness:** the `LIKE` ignores the species. On an event with two species tags,
  filtering "species A with confidence > 0.8" also matches if *species B's* confidence is
  above 0.8. The dev data has 19 such events.

**Step 1: Sonari only, no ecohub change.** Match the feature that belongs to the tag
instead of any confidence feature:

```sql
f.name IN (prefix || ':' || tag.value, prefix)  -- prefix = 'species_confidence' for birdedge, else 'detection_confidence'
```

The suffixed name is ecohub's current format. The plain name covers older single-species
imports. Both are exact lookups on the feature primary key `(sound_event_annotation_id, name)`
instead of a `LIKE`. This fixes the wrong-species match and removes most of the per-row
cost. It's the same change in three places (filter, median filter, tag stats).

> **Decided in §8.4:** the column comes with the model labels per stage (sonari#150),
> and new writes put confidence only on the link.

**Step 2: with ecohub, optional.** Add `confidence float8 NULL` to
`sound_event_annotation_tag`, the row that already says "this event has this species". The
filters then need one join, with no feature and no user lookup. Requires:
- a backfill by exact name match (on dev this covers 4,406 of 5,728 species links; the rest
  are manual tags without confidence);
- ecohub's writer setting `confidence` on the link rows it already creates;
- ecohub's clone path copying the new column;
- a decision on non-species tags (see open questions).

Only worth doing if step 1 isn't fast enough on production.

### 2.2 Event bounds

> **Superseded by §7.2:** the plan is now real columns with a bridge trigger instead of
> generated columns. The analysis below still describes today's cost.

**Today:** ecohub writes the geometry as JSON into `sound_event_annotation.geometry`
(`varchar`). The frequency filters run `CAST(CAST(geometry AS json)->'coordinates'->1 AS FLOAT)`
on every candidate row ([filters/annotation_tasks.py:1042](../back/src/sonari/filters/annotation_tasks.py#L1042),
[:1082](../back/src/sonari/filters/annotation_tasks.py#L1082)). No index can serve them.

**Step 1: Sonari only, no ecohub change.** Stored generated columns that Postgres
computes from the JSON on every write. ecohub keeps writing the geometry exactly as today.

```sql
ALTER TABLE sound_event_annotation
  ADD COLUMN start_time float8 GENERATED ALWAYS AS
    (((geometry::jsonb)->'coordinates'->>0)::float8) STORED,
  ADD COLUMN end_time float8 GENERATED ALWAYS AS
    (((geometry::jsonb)->'coordinates'->>(CASE WHEN geometry_type = 'BoundingBox' THEN 2 ELSE 1 END))::float8) STORED,
  ADD COLUMN low_freq float8 GENERATED ALWAYS AS
    (CASE WHEN geometry_type = 'BoundingBox' THEN ((geometry::jsonb)->'coordinates'->>1)::float8 END) STORED,
  ADD COLUMN high_freq float8 GENERATED ALWAYS AS
    (CASE WHEN geometry_type = 'BoundingBox' THEN ((geometry::jsonb)->'coordinates'->>3)::float8 END) STORED;
```

I tested this on Postgres 13 with a temporary copy of all 5,786 dev events. Every
`BoundingBox` and `TimeInterval` row converts, and `end_time >= start_time` holds for
all of them. Other geometry types get `NULL`, which matches how the current filters
treat them. The frequency filters then become plain comparisons.

Trade-offs:
- Every event insert parses its JSON once more. That cost lands on ecohub's import, so
  measure it during a test import before rolling it out.
- Adding the columns rewrites the table once (`ACCESS EXCLUSIVE` lock): plan minutes of
  downtime per 10M events.
- Only worth doing if frequency filters are actually used on large projects. Check
  `pg_stat_statements` first.

**Derived feature rows:** older imports also stored `low_freq`, `high_freq`, `duration`
and `bandwidth` as four feature rows per event (3,724 of 9,591 feature rows on dev).
ecohub's current writer no longer creates them. They can be computed from the geometry, so
deleting them shrinks the feature table and its index. Check first that no export, Grafana
dashboard or ecohub process reads them.

### 2.3 Correction stats (done, no schema change)

> **Replaced by §7.3:** with versions in the database, the stats
> read from there and the GUANO files are only read by the backfill in §7.4.

The correction stats on the project overview and the corrections export compare the
predictions in the GUANO files with what reviewers made of them
([prediction_corrections.py](../back/src/sonari/services/prediction_corrections.py)).
They read ecohub's output as it is and need no database change:

- **Read at runtime:** only the GUANO files of recordings with a completed or verified
  task are read, when someone opens the stats or runs the export. No migration, no
  backfill, nothing stored.
- **Cache:** parsed files stay in memory per worker until their modification time or
  size changes. Each worker reads a file once.
- **Cost on large projects:** one small file read per reviewed recording on the first
  request, then database queries only. If projects with tens of thousands of reviewed
  recordings make the first request too slow, store the parsed predictions in a
  `sound_event_prediction` table, filled the first time a recording is read. That would
  be the first migration this feature needs.
- **Species codes:** a static copy of ecohub's mapping
  ([detector_taxonomy.py](../back/src/sonari/services/detector_taxonomy.py)), to keep in
  sync with ecohub by hand.

---

## 3. Index plan

### 3.1 Drop: duplicates and indexes covered by a longer index

Each of these costs write time on every insert, including ecohub's imports, and takes
space in shared buffers, without serving a query that another index doesn't serve equally
well. Names are from the dev database. Check them on production with `\d+ <table>` first.

| Table | Drop | Covered by |
|---|---|---|
| `annotation_task_tag` | `ix_clip_annotation_tag_tag_id` | exact duplicate of `ix_annotation_task_tag_tag_id` (left over from a rename) |
| `annotation_task_tag` | `ix_clip_annotation_tag_created_by_id` | exact duplicate of `ix_annotation_task_tag_created_by_id` |
| `annotation_task_tag` | `ix_annotation_task_tag_annotation_task_id` | `uq_annotation_task_tag_annotation_task_id (annotation_task_id, tag_id, created_by_id)` |
| `sound_event_annotation_tag` | `ix_sound_event_annotation_tag_sound_event_annotation_id` | `uq_… (sound_event_annotation_id, tag_id, created_by_id)` |
| `sound_event_annotation_tag` | `ix_sound_event_annotation_tag_tag_id` | `ix_sound_event_annotation_tag_tag_id_sea_id (tag_id, sound_event_annotation_id)` |
| `sound_event_annotation_feature` | `ix_…_sound_event_annotation_id` | primary key `(sound_event_annotation_id, name)` |
| `annotation_task_feature` | `ix_…_annotation_task_id` | primary key `(annotation_task_id, name)` |
| `recording_feature` | `ix_…_recording_id` | primary key `(recording_id, name)` |
| `annotation_task` | `ix_annotation_task_annotation_project_id` | `uq_annotation_task_annotation_project_id (annotation_project_id, recording_id, start_time, end_time)` |
| `annotation_status_badge` | `ix_annotation_status_badge_annotation_task_id` | `uq_… (annotation_task_id, user_id, state)` |
| `dataset_recording` | `ix_dataset_recording_dataset_id` | primary key `(dataset_id, recording_id)` |
| `recording` | `ix_recording_date_time` | `ix_recording_recorded_at` (§1.1) |

Also remove `index=True` from the matching model columns, or Alembic autogenerate will
recreate them.

**Check before dropping:** `created_by_id` indexes on the large tables
(`sound_event_annotation`, `sound_event_annotation_tag`). A few detector users own almost
every row, so these indexes have very low selectivity. Their main use is the cascade check
when a user is deleted, which almost never happens. Look at `idx_scan` in
`pg_stat_user_indexes` on production. If it's near zero, drop them, and replace the one on
`sound_event_annotation` with the composite index below.

### 3.2 Add

| Index | Serves |
|---|---|
| `sound_event_annotation (annotation_task_id, created_by_id)` | ecohub re-import: `DELETE … WHERE annotation_task_id = ? AND created_by_id = ?` (speeds up ecohub without changing it). Also replaces the index on `annotation_task_id` alone, which PR 3 drops. |
| `recording (recorded_at, id)` | Date filters and sorting (§1.1) |
| Partial `annotation_task (annotation_project_id, id) WHERE NOT done` | Open-tasks views (§1.2); not done, depends on §1.2 |
| `recording USING gin (path gin_trgm_ops)` (needs `CREATE EXTENSION pg_trgm`; PR 3 skips it with a warning if the extension can't be installed) | `search_recordings`: `path ILIKE '%term%'` ([filters/annotation_tasks.py:319](../back/src/sonari/filters/annotation_tasks.py#L319)) |
| ~~`tag USING gin (value gin_trgm_ops)`~~ not done | Tag search ORs `key`, `value` and species ids ([tag_management.py:192](../back/src/sonari/api/tag_management.py#L192)), so an index on `value` alone can't serve it, and the tag table is small. |
| Later, with §2.2: `sound_event_annotation (annotation_task_id, low_freq, high_freq)` | Frequency filters |
| Later, with §2.1 step 2: `sound_event_annotation_tag (tag_id, confidence)` | Confidence filters |

On production, create every new index with `CREATE INDEX CONCURRENTLY` so tables stay
writable during imports. Alembic needs `op.create_index(..., postgresql_concurrently=True)`
inside an `autocommit_block()`.

---

## 4. Postgres setup

### 4.1 Connection pools

**Done on `main`** ([database.py:184-195](../back/src/sonari/system/database.py#L184-L195)):
pools are sized per process from the environment, `SONARI_DB_POOL_SIZE` (default 5)
and `SONARI_DB_MAX_OVERFLOW` (default 10). Before, every engine used 50 + 50, so up to
700 connections from Sonari alone on 8 cores, against `max_connections=400`. ecohub
calls the same `create_async_db_engine`, so it picks up the new defaults as well.

**Still open:**

| Setting | Now | Proposed | Why |
|---|---|---|---|
| `pool_timeout` | 5 s | 30 s | Under load, a request should wait for a connection rather than fail after 5 s |
| ecohub writer | inherits 5 + 10 | `SONARI_DB_POOL_SIZE=2`, `SONARI_DB_MAX_OVERFLOW=0` in ecohub's environment | The writer works sequentially and needs at most 2; no ecohub code change since the values come from the environment |
| `max_connections` | 400 | 150 | See the rule below and §4.2 |

**Rule:** `workers × (pool_size + max_overflow)` + ecohub processes × their pool +
Grafana + about 10 for admin should stay below `max_connections`. With 7 web workers at
the defaults that's 7 × 15 = 105, plus ecohub, Grafana and admin, so roughly 140.
`max_connections = 150` fits that, or lower `SONARI_DB_MAX_OVERFLOW` to 5 (7 × 10 = 70)
for more headroom. Fewer connections also make the higher `work_mem` in §4.2 safe.

If that's ever not enough, put **PgBouncer** in transaction mode in front of Postgres.
asyncpg caches prepared statements, which breaks in transaction mode unless PgBouncer is
1.21+ with `max_prepared_statements` set, or the engine passes
`connect_args={"statement_cache_size": 0}`.

### 4.2 Server settings

For a host with 16 GB RAM, 8 cores and SSD storage, assuming about 8 GB can go to
Postgres. Scale `shared_buffers` and `effective_cache_size` with the RAM that's really
available. The dev host runs Postgres next to ecohub and is already swapping.

| Setting | Default today | Proposed | Why |
|---|---|---|---|
| `max_connections` | 400 | 150 | See §4.1 |
| `shared_buffers` | 128 MB | 2–4 GB | Keep hot indexes in memory |
| `effective_cache_size` | 4 GB | 6–10 GB | Lets the planner choose index scans |
| `work_mem` | 4 MB | 32 MB | Sorts and hashes for the task index stop spilling to disk (safe with 150 connections) |
| `maintenance_work_mem` | 64 MB | 512 MB–1 GB | Faster index builds and vacuum |
| `max_wal_size` | 1 GB | 8 GB | Imports stop forcing a checkpoint every few minutes |
| `checkpoint_timeout` | 5 min | 15 min | Fewer, smoother checkpoints |
| `checkpoint_completion_target` | 0.5 (PG 13) | 0.9 | Spreads checkpoint I/O out |
| `wal_compression` | off | on | Less WAL during imports |
| `random_page_cost` | 4 | 1.1 | SSD: random reads are cheap |
| `effective_io_concurrency` | 1 | 200 | SSD |
| `jit` | on | off | JIT compilation costs more than it saves for these short OLTP queries |
| `shared_preload_libraries` | – | `pg_stat_statements` | Find the expensive queries |
| `log_min_duration_statement` | -1 | 1000 ms | Log slow queries |
| Container `shm_size` | 128 MB | 1 GB | Parallel queries need shared memory |

Pass these with `-c` flags in the compose `command`, or mount a `postgresql.conf`
under `etc/sonari-db`.

### 4.3 Per-role settings

Settings that should differ by client belong on the database role, not the server:

```sql
-- Web app: no query or idle transaction may hold the app hostage
ALTER ROLE ts_sonari SET statement_timeout = '30s';
ALTER ROLE ts_sonari SET idle_in_transaction_session_timeout = '60s';

-- Separate import role for ecohub: faster commits, data is re-importable
CREATE ROLE ts_sonari_ingest LOGIN PASSWORD '…' IN ROLE ts_sonari;
ALTER ROLE ts_sonari_ingest SET synchronous_commit = off;
ALTER ROLE ts_sonari_ingest SET statement_timeout = '0';
```

With `synchronous_commit = off`, a crash can lose the last few hundred milliseconds of
commits from that role. For imports that's acceptable, because ecohub can import them
again. ecohub only has to switch to the new credentials; its code doesn't change.

Exports may need longer than 30 s. Run them with `SET LOCAL statement_timeout` in their
transaction, or move them to a background job (§5).

### 4.4 Autovacuum on the large tables

With the default `autovacuum_vacuum_scale_factor = 0.2`, a 5M-row table is vacuumed only
after about 1M dead rows. ecohub re-imports delete and re-insert events, so tables bloat
and statistics go stale.

```sql
ALTER TABLE sound_event_annotation         SET (autovacuum_vacuum_scale_factor = 0.01, autovacuum_analyze_scale_factor = 0.005);
ALTER TABLE sound_event_annotation_tag     SET (autovacuum_vacuum_scale_factor = 0.01, autovacuum_analyze_scale_factor = 0.005);
ALTER TABLE sound_event_annotation_feature SET (autovacuum_vacuum_scale_factor = 0.01, autovacuum_analyze_scale_factor = 0.005);
ALTER TABLE annotation_task                SET (autovacuum_vacuum_scale_factor = 0.01, autovacuum_analyze_scale_factor = 0.005);
```

Also run `ANALYZE` on these tables after a large import finishes.

### 4.5 Version

Postgres 13 has been end-of-life since November 2025. Upgrade to 17. Relevant gains here:
lower memory use and faster `VACUUM` (17), faster B-tree lookups for `IN (…)` lists (17),
`pg_stat_io` for I/O analysis (16), and continued security fixes. An upgrade needs
`pg_dump`/`pg_restore` or `pg_upgrade` into a new data directory. The `postgres:13`
image can't be upgraded in place.

---

## 5. Expensive operations

Ordered by expected impact. "Hot path" means it runs during normal annotation work.

| # | Operation | Where | Problem | Fix |
|---|---|---|---|---|
| 1 | Task stats | `annotation_tasks.get_stats` | Loaded every task and badge into Python | **Done (PR 1).** With §1.2 it becomes a plain `GROUP BY` |
| 2 | Refetch after each edit | Frontend mutations | Every click refetched index, stats and lists | **Done (PR 2)** |
| 3 | Navigation index (hot path) | `GET /annotation_tasks/index`, `pageSize = -1` | Filters, joins and sorts the whole project, returns every row | **Partly done (PR 1).** With §1.1 and §1.2 the sort and status filter use indexes. If still slow, load a window around the current task |
| 4 | Page totals (hot path) | `count(*) OVER ()` in [utils.py](../back/src/sonari/api/common/utils.py) | Builds the entire filtered set to count it | Above about 10k matches, return an estimate or "10,000+" |
| 5 | Night/day filter | [routes/annotation_tasks.py:24](../back/src/sonari/routes/annotation_tasks.py#L24) | Python, after pagination; wrong totals; ignored by the index | PR 3 (`is_night` / `is_day` columns) |
| 6 | Stats export, PROBAT export, Multibase export | [exports/data/query_builder.py:53](../back/src/sonari/exports/data/query_builder.py#L53) | Loads every task in the selected projects with recording, datasets, badges, users, events, tags, features and notes into memory, unbatched | Aggregate the stats export in SQL. Stream the others in batches like `extract_batch` already does |
| 7 | Species counts per project | [annotation_projects.py:135](../back/src/sonari/api/annotation_projects.py#L135) | Six `count(DISTINCT …)` over task × badge × event × tag. It *is* cached (5 min TTL), but see #8 | With §1.2, a plain `GROUP BY` that's cheap enough without a cache |
| 8 | In-process cache | [cache.py](../back/src/sonari/cache.py) | One global `asyncio.Lock`: computing one project's counts blocks every other cache miss in that worker. Invalidation only reaches the worker that handled the edit, so other workers serve values up to 5 min old | Lock per key. Invalidate across workers (Postgres `LISTEN/NOTIFY`, or a version number in a small table), or drop the cache once #7 is cheap |
| 9 | Tag management list | [tag_management.py:90](../back/src/sonari/api/tag_management.py#L90) | Correlated `count(*)` per tag over all tag links on every list call | Cached counts per tag, refreshed in the background or after imports |
| 10 | Recording and tag search | `ILIKE '%term%'` | Sequential scan | Trigram indexes (§3.2) |
| 11 | Import writes | ecohub `sonari_writer` | Commits per step, ORM per-row inserts, no rollback after an error in a batch | ecohub-side; covered in the import analysis. Sonari helps with §3.1, §3.2 (re-import index) and §4.3 (`synchronous_commit=off`) |
| 12 | Confidence and median filters (lower priority) | [filters/annotation_tasks.py:795, :920](../back/src/sonari/filters/annotation_tasks.py#L795) | Five joins plus `LIKE`; can match the wrong species | §2.1 step 1 (Sonari only) |
| 13 | Frequency filters (lower priority) | [filters/annotation_tasks.py:1042, :1082](../back/src/sonari/filters/annotation_tasks.py#L1042) | JSON parsed per row | §2.2 step 1, if the filters are used on large projects |
| 14 | Event JSON on read (lower priority) | `GeometryType.process_result_value` ([models/base.py:53](../back/src/sonari/models/base.py#L53)) | Pydantic validates the geometry JSON of every loaded event | Fine at page sizes. With §2.2, list endpoints that only need bounds can select the columns instead of the ORM entity |

---

## 6. Rollout

Each step is independent and can be reverted on its own. Order is by benefit per effort.
Steps A–G need no ecohub code change; at most new credentials or pool values.

| Step | Contents | Risk | Downtime |
|---|---|---|---|
| A | §4.2 server settings, §4.3 roles, §4.4 autovacuum, `pg_stat_statements` | Low | Postgres restart |
| B | §4.1 remaining pool settings: `pool_timeout`, ecohub's environment, `max_connections` (pool sizes are done) | Low | App restart |
| C | §3.1 drop redundant indexes, §3.2 trigram and re-import indexes | Low; check `idx_scan` first | None (`CONCURRENTLY`) |
| D | §1.1 `recorded_at`, PR 3 night/day | Low | Short rewrite of `recording` |
| E | §1.2 status flags + trigger, simplify stats/filters/species counts | Medium: trigger logic | None |
| F | §5 #6 exports, #8 cache, #9 tag counts, §1.3 task duration | Low | None |
| G | Postgres 17 | Medium | Dump/restore window |
| **Lower priority: data from ecohub** | | | |
| H | §2.1 step 1: exact confidence name match (Sonari only) | Low; changes results for multi-species events | None |
| I | §2.2 step 1: generated bound columns, if frequency filters are slow; then delete derived feature rows | Medium: table rewrite, extra parse per import insert | Minutes per 10M events |
| J | §2.1 step 2: confidence on the tag link, with ecohub writer and clone changes | Medium: two-project release | None |
| **Originals and history (§7), replaces I** | | | |
| K | §7.2 steps 1–3: geometry columns, bridge trigger, batched backfill, filters on columns | Medium: trigger and backfill on the largest table | None |
| L | §7.3 sound event versions, written in the routes, task timeline, project stats from the database | Medium: new feature, every sound event query filtered | Raise the pin together (§7.5) |
| M | §7.4 GUANO backfill per project, on request | Low | None |
| N | §7.2 steps 4–5 after ecohub raises the `sonari` pin: drop trigger, JSON column and derived feature rows | Medium: needs ecohub on the new pin first | None |

Measure the top 20 queries in `pg_stat_statements` after step A as a baseline, and
compare after each later step. That also decides whether H–J are needed at all.

---

## 7. Sound event versions (edit history)

Goal: show per task and per project what reviewers changed compared with the model's
predictions (yolobat, birdedge, anuravox), and who changed it when. The database becomes
the source. The GUANO files are only read once per project, when someone asks for it
(§7.4).

### 7.0 Status

**Implemented** (migration `d2f6b8a4c0e1`, replacing the first design with separate
history tables, `b8d4f0e2a6c3`, which was never deployed):
- Old states of edited sound events are versions: rows of `sound_event_annotation` itself
  (§7.3). About 10 % of events are expected to be edited, so the table grows by roughly
  10–20 %.
- The five sound event routes and the bulk tag replace and delete write versions. Tag
  merges move version tags like any other tag link.
- `GET /annotation_tasks/detail/history/` returns a task's versions; the annotate view's
  "Edit history" panel shows a log and a time slider that draws past states in the
  spectrogram.
- The project overview's "Correction stats" read the database
  (`GET /annotation_projects/detail/prediction_history/`). A prediction is an imported
  event with a detector confidence. Without a version, the confidence feature names
  (`detection_confidence:<species>`) give the predicted species, so earlier relabels that
  kept the confidence show up without a backfill.
- "Load predictions from GUANO" (`POST …/prediction_history/backfill/`, migration
  `c9e5a1f3b7d4`, table `prediction_backfill`) stores GUANO predictions as versions (§7.4).

Still open: the corrections CSV export reads the GUANO files at runtime; §7.2 geometry
columns; ecohub's pin (§7.5).

Facts found while implementing:
- **Edits change the owner.** Every geometry or tag edit calls `mark_as_edited_by_user`,
  which sets `created_by_id` to the editor and deletes the confidence features (except
  for the users `birdedge` and `yolobat`). The version is copied *before* that call; it's
  the only place where the detector owner and the confidence survive.
- **Reprocessing doesn't delete edited events.** ecohub deletes only events still owned by
  the detector user, so edited events survive. Side effect for ecohub: re-adding
  detections next to surviving edited events probably creates duplicates.
- **SQLite reuses ids** after deleting the newest row. The migration rebuilds
  `sound_event_annotation` on SQLite once with `AUTOINCREMENT`; Postgres only gets columns.

### 7.1 Decisions

| Question | Decision |
|---|---|
| Where do old states live? | **In `sound_event_annotation`, as versions.** One copy per event and edit session, made before the session's first change. The live event keeps its id. |
| How detailed is the history? | **One state per edit session.** The frontend sends one `X-Sonari-Edit-Id` per sound event edit mode and one per grouped action (`runBatch`); a bulk request is one session. Without the header, each request is its own session. The log shows the difference between consecutive states. |
| Deletes | **Copy, then delete.** The copy has `version_reason = 'deleted'` and holds the event's last state. An event created and deleted in the same session leaves nothing. |
| Which events? | **All edited events**, imported or drawn in Sonari. |
| Tags | **Normal tag links** on the version row. Merges move them with the others; the history shows today's tag names. |
| ecohub reprocessing | **Allowed to delete as today.** Only live events are affected (§7.5). |
| GUANO backfill | **Background task in the app**, restartable (§7.4). |

Facts these rely on (dev database, ecohub at the time of writing):
- ecohub doesn't call Sonari's HTTP API. It writes with Sonari's own ORM models from the
  `sonari` package pinned in ecohub's `pyproject.toml` (`tag = "2026.7.1"`). A schema change
  reaches ecohub only when that pin is raised.
- Model events are owned by a user named after the detector (`yolobat`: 4,419 events,
  `birdedge`: 12). The project name gives the detector (`parse_project_name`).
- On reprocessing into an existing project, ecohub deletes all of the detector user's
  events in the task and re-adds them (`sonari_writer._create_event`).
- All user edits go through [routes/sound_event_annotations.py](../back/src/sonari/routes/sound_event_annotations.py)
  or the bulk routes. ecohub uses `api.sound_event_annotations` directly, never these
  routes, so versions catch every user edit and none of ecohub's writes.
- Dev has only `BoundingBox` (5,676) and `TimeInterval` (110) geometries.

### 7.2 Geometry as columns

Replaces §2.2 step 1 (generated columns). Plain nullable columns avoid the one-time table
rewrite and become the source of truth.

```sql
ALTER TABLE sound_event_annotation
  ADD COLUMN start_time float8,   -- instant: nullable, no default
  ADD COLUMN end_time   float8,
  ADD COLUMN low_freq   float8,   -- NULL for TimeInterval
  ADD COLUMN high_freq  float8;
```

Steps:
1. **Bridge trigger.** A `BEFORE INSERT OR UPDATE OF geometry` trigger fills the four
   columns from the JSON. ecohub keeps writing with its old pinned models, which know
   nothing about the columns, and its rows still get correct values. The cost is one JSON
   parse per insert, only until step 5.
2. **Backfill** existing rows in batches by id range, about 50k rows per transaction,
   from a script outside Alembic. There's no long lock, and the app keeps running.
3. **Read from the columns.** Switch the frequency and time filters, sorting and exports
   from `CAST(geometry AS json)` to the columns. Add indexes only where
   `pg_stat_statements` shows a need, `CONCURRENTLY`.
4. **Sonari's ORM writes the columns.** `geometry` stays accepted as a constructor
   argument and readable as a property built from the columns. ecohub's code
   (`SoundEventAnnotation(geometry=...)`) keeps working unchanged after raising the pin.
5. **After ecohub runs on the new pin:** drop the trigger and the `geometry` column.
   Make `start_time`/`end_time` required with `CHECK (...) NOT VALID`, then `VALIDATE`.
   Neither step blocks writes for long.

The derived feature rows (`low_freq`, `high_freq`, `duration`, `bandwidth`) can be deleted
in step 5 too, after the check in open question 2.

### 7.3 Versions in `sound_event_annotation`

```sql
ALTER TABLE sound_event_annotation
  ADD COLUMN edit_id            uuid,       -- session that produced this state; NULL for imports
  ADD COLUMN version_of_id      int,        -- on versions: the live event's id (no FK)
  ADD COLUMN superseded_on      timestamp,  -- NULL = live event
  ADD COLUMN superseded_by_id   uuid REFERENCES "user"(id) ON DELETE SET NULL,
  ADD COLUMN superseded_edit_id uuid,       -- session that replaced this state
  ADD COLUMN version_reason     text;       -- edited | deleted | guano
CREATE INDEX ix_sound_event_annotation_version_of_id ON sound_event_annotation (version_of_id);
```

`version_of_id` has no foreign key: versions outlive the event, and ecohub's mass deletes
don't have to look up referencing rows. Event ids are never reused. On Postgres the
columns are nullable without default, so adding them doesn't rewrite the table.

**Writing** ([services/sound_event_history.py](../back/src/sonari/services/sound_event_history.py)),
in the same transaction as the edit:
1. `capture` reads the live rows, tag links and features of the events about to change,
   skipping events whose `edit_id` is already the current session.
2. After the change, `save` inserts a version for each event that actually changed
   (`superseded_*` set, `version_of_id` = the event), copies its tag links and features,
   and sets the live event's `edit_id` to the session.
3. Deletes call `record_deleted` first (reason `deleted`).

**Hiding versions.** Every ORM query must see live events only. A `do_orm_execute` hook
([models/sound_event_versions.py](../back/src/sonari/models/sound_event_versions.py))
adds `superseded_on IS NULL` to every ORM SELECT, UPDATE and DELETE involving the entity,
in joins, subqueries and relationship loads. It's registered on SQLAlchemy's `Session`
class when `sonari.models` is imported, so it covers ecohub's sessions too. Code that
needs versions opts in with `execution_options(**INCLUDE_VERSIONS)`.

Not covered, and handled explicitly:
- Subqueries whose only reference to the entity is in `WHERE`
  (`select(1).where(Sea...)`, `exists().where(...)`): use `select_from(Sea)`.
- `INSERT … SELECT`: add `models.live()`.
- Core statements on the bare table (guided tour clone, fixture export): add
  `superseded_on IS NULL`.
- Queries on `sound_event_annotation_tag` or `_feature` alone (tag usage counts, feature
  names): join the event.

A test guard ([tests/conftest.py](../back/tests/conftest.py)) checks every statement the
test suite executes: one that reads `sound_event_annotation` more often than it filters
on `superseded_on` fails, unless it opted in.

**Reading.**
- **Task view:** the versions of the task plus the live events. An event's states are
  its versions (oldest first) and the live event; each version names the session that
  replaced it, so the state after any session is known exactly. The slider shows these
  states, the log the differences between them.
- **Project stats:** the oldest version of each event against the live event (or its
  delete). A version with a confidence feature, or a GUANO version, is a prediction.

| Outcome | How it's derived |
|---|---|
| confirmed | prediction without a version, or whose oldest version has the tag still on the live event |
| relabeled | oldest version's tag replaced by a tag with a pairable key |
| tag removed / box changed | oldest version differs from the live event |
| deleted | prediction whose event no longer exists |
| added | tags of events drawn by reviewers |

### 7.4 GUANO backfill on request

> **Superseded by §8.12:** GUANO stays only as an option of the corrections export;
> the backfill and its versions are removed.

For edits made before versions existed, the original predictions can only come from the
GUANO files.
- "Load predictions from GUANO" per project starts the backfill. It reuses the matching
  in [prediction_corrections.py](../back/src/sonari/services/prediction_corrections.py)
  (exact box first, then IoU ≥ 0.3), and refuses match rates below 80 %.
- **Only tasks that are completed or verified** are read.
- **A matched detection** whose event changed and has no version yet gets a version with
  `version_reason = 'guano'` as its oldest state, with the predicted tags and confidence.
- **An unmatched detection** gets a GUANO version with `version_of_id = NULL`, counted as
  deleted.
- Who changed what, and when, before versions existed isn't known: those tasks show
  "import vs. now" without intermediate steps.

**How it runs:** a FastAPI background task with its own session, one run per project
(`prediction_backfill` holds state, progress and match rate). It commits every 50 tasks;
a rerun skips tasks that already have GUANO versions, and a run without progress for
10 minutes counts as dead.

### 7.5 What ecohub has to do

Raise the `sonari` pin to a version with §7.3, and deploy it together with Sonari:
- **Reprocess delete** (`sonari_writer.py`, `delete(SoundEventAnnotation).where(created_by_id
  == detector, annotation_task_id == task)`) is an ORM DELETE, so the hook limits it to live
  events. Versions keep the detector as owner; without the new pin, this delete would
  remove them.
- **Task clone** (`_clone_annotations_from_project`) selects the source task's events with
  the ORM, so the hook leaves versions out. Without the new pin, it would copy versions
  into the new task as live events.
- No code change in ecohub is needed for either, as long as both stay ORM statements.

Stop ecohub during the migration window, so an old ecohub doesn't run against the new
schema.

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
  created_on         timestamptz NOT NULL,
  CONSTRAINT uq_postprocess_revision UNIQUE NULLS NOT DISTINCT (ecohub_run_id, ecohub_revision_id)
);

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
1. Find links that would collide under the new rule (pairs with `created_by_id` NULL, from
   old imports) and delete exact duplicates. A failed `CONCURRENTLY` build leaves an
   invalid index behind, so this check comes first.
2. Outside a transaction (Alembic `autocommit_block`):
   ```sql
   CREATE UNIQUE INDEX CONCURRENTLY uq_sound_event_annotation_tag_stage
     ON sound_event_annotation_tag (sound_event_annotation_id, tag_id, created_by_id, source_class)
     NULLS NOT DISTINCT;
   ```
3. Drop the old constraint (short lock). The new index starts with
   `sound_event_annotation_id`, so it serves lookups by event as the old one did.

It stays a unique index, not a constraint. Nothing uses `ON CONFLICT` on this table
(ecohub's writers checked at ecohub f7ba390f). In the model:
`Index(..., unique=True, postgresql_nulls_not_distinct=True)`. SQLite has no
`NULLS NOT DISTINCT`. For SQLite the migration builds a unique index on
`COALESCE(created_by_id, '')` and `COALESCE(source_class, '')` instead.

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
- Readers take the link's confidence and fall back to the features for old rows:
  - confidence and median filters ([filters/annotation_tasks.py](../back/src/sonari/filters/annotation_tasks.py));
  - tag stats ([api/annotation_tasks.py](../back/src/sonari/api/annotation_tasks.py));
  - bulk tag replace;
  - history (`confidence_for`), prediction stats and prediction corrections;
  - exports (ProBat, MultiBase, dump, extractors).
- This is §2.1 step 2. It answers open question 4: per-tag confidence on every model link.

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
them stay a known side effect (§7.0). They keep the labels they had.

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

### 8.9 Reset to model label (sonari#154)

For one event or a selection:
1. Save the current state as a version with `version_reason = reset`. It holds the human
   labels, the rejections and, if the user moved it, the moved box.
2. If the user moved the box (`detector_user_id` set, `detector_box_index` NULL), restore
   from the event's **latest version with a box index**, i.e. its state just before the
   first move: the geometry (this settles sonari#154 task 2: geometry resets too) and the
   model links. The box index comes back only if both hold:
   - the version's `detector_run_id` equals the newest `detector_run_id` among the model
     user's live events in the task (ecohub run ids only grow), so the index refers to the
     current detector stage;
   - no live event in the task holds that index for the model user.

   Then revisions find the box again. Otherwise the box keeps no index and stays out of
   revisions, e.g. after a re-import gave its index to a new box.
3. Delete the human links, rejections included, on keys the model writes: `species`,
   `type`, `pass`, `pass_state`. Other human tags stay.
4. Set `created_by_id` back to `detector_user_id`.

An event the user never moved has the latest model links already. A moved box gets the model
labels from just before the move, which may be one or more revisions old, until the next
revision updates it (accepted gap, §8.0).

**Events without a box** (written before this migration, `detector_user_id` NULL): reset
restores geometry and model links from the latest model-owned version, and sets the owner to
that version's author. Reset isn't offered when such an event has no model-owned version:
boxes drawn by a human, and events edited before versions existed. GUANO versions are never
used (§8.12).

### 8.10 History and correction stats

- **API:** `SoundEventVersionTag` and the live event's tags get `source_class`,
  `confidence` (link first, then features) and the revision: run id, trigger,
  `created_on`, `detail`.
- **UI** (`AnnotationTaskHistory.tsx`, `soundEventTimeline.ts`):
  - the source of each model label, e.g. "run 812, first analysis", "run 812, re-apply
    after a species list change", "run 812, bundle 2027.1.2";
  - a hint when a label comes from an older revision than the newest one of its run: moved
    boxes, and events a re-import left behind (§8.7);
  - rejections shown as "rejected <tag>", `reset` as "reset to model label".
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

- Bat `species:` tags store taxonomy codes (`species:Ppip`); sonari#156 migrates existing
  tags.
- Each user picks the display in `user.species_display`, default `scientific`, so nobody
  sees a change after the migration. It applies wherever a species is shown: annotation
  view, task table, filters, tag pickers.
- Code to name goes through `catalogs/species.json`, generated from the taxonomy
  (sonari#155). It holds class codes of merged classes too (`Mbart`, `Plecotus`):
  species-list and pass labels can be a class code (S0-l), and display, search and exports
  have to resolve them.
- Exports (ProBat and others) write scientific names through the catalog.
  `services/detector_taxonomy.py` and the prediction corrections read codes.
- Search, filters and tag pickers accept a code or any name and find the code.

### 8.12 GUANO only in the corrections export

Decided 2026-12-14, ticket sonari#158.
- The corrections CSV export reads the history by default and offers the GUANO files as
  an option.
- The correction stats read versions and model links only.
- "Load predictions from GUANO" goes: button, endpoint and background task. A migration
  deletes the existing `guano` versions and the `prediction_backfill` table. They can be
  rebuilt from the GUANO files, which the export reads directly.
- Reset never uses GUANO.

This supersedes §7.4.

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
   window, as in §7.5.
2. ecohub with ecohub#380 and #397, with the `sonari` pin raised.
3. Run the sonari#156 migration again. It's idempotent and picks up names written in
   between.

### 8.15 Not in this design

- Geometry as columns (§7.2): revisions match by box index, not by bounds.
- Keeping earlier model output per revision. It would close both accepted gaps (§8.0) at
  the cost of one set of links per box and revision.
- A pass entity, passes across files.
- Duplicates next to human-owned events after a re-import (§7.0).

## Open questions

1. **Production host size:** the memory figures in §4.2 assume about 8 GB for Postgres.
2. **Are the derived feature rows used outside Sonari** (Grafana dashboards, ecohub,
   external exports)? Grafana has its own read role on this database
   (`etc/sonari-db/grafana-select-grants.sql` in the backend deployment folder), so check
   its queries before deleting rows or tables.
3. **Multi-species events (§2.1 step 1):** matching confidence per species changes filter
   results for events with several species tags. Confirm with the people who use the
   confidence filters that the per-species behaviour is what they expect.
4. **Answered in §8.4:** every model link has its own confidence. ~~**Confidence for non-species tags (§2.1 step 2):** fall back to the event's maximum
   confidence, or match only per-tag confidence?~~
5. **Generated columns vs. ecohub-computed values (§2.2):** generated columns need no
   ecohub change and can't drift out of sync, but they add a parse to every import insert
   and rewrite the table once. The alternative is for ecohub to write the bounds directly,
   which needs a coordinated release.
