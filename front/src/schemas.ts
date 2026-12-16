import { z } from "zod";

import {
  DEFAULT_CMAP,
  DEFAULT_FILTER_ORDER,
  DEFAULT_OVERLAP_PERCENT,
  DEFAULT_SCALE,
  DEFAULT_WINDOW,
  DEFAULT_WINDOW_SIZE_SAMPLES,
  MAX_SAMPLERATE,
  MIN_DB,
  MIN_SAMPLERATE,
} from "@/constants";

export const UserSchema = z.object({
  id: z.string().uuid(),
  username: z.string(),
  email: z.string().email().optional(),
  name: z.string().nullable().optional(),
  is_superuser: z.boolean().nullish(),
  /** How bat species are shown: taxonomy code, scientific, German or English name. */
  species_display: z.enum(["code", "scientific", "de", "en"]).default("scientific"),
});

export const AuthConfigSchema = z.object({
  server_url: z.string(),
  application: z.string(),
  client_id: z.string(),
  account_url: z.string().nullable().optional(),
});

export const AppTokenPermissionsSchema = z.enum(["read", "write", "read_write"]);

export const AppTokenPublicSchema = z.object({
  id: z.string().uuid(),
  title: z.string(),
  created_on: z.coerce.date(),
  expires_at: z.coerce.date().nullable().optional(),
  revoked_at: z.coerce.date().nullable().optional(),
  can_read: z.boolean(),
  can_write: z.boolean(),
  permissions: AppTokenPermissionsSchema,
});

export const AppTokenCreatedSchema = AppTokenPublicSchema.extend({
  token: z.string(),
});

export const AppTokenCreateSchema = z.object({
  title: z.string(),
  expires_at: z.string().datetime().nullable().optional(),
  permissions: AppTokenPermissionsSchema.optional(),
});

export const TagSchema = z.object({
  key: z.string(),
  value: z.string(),
  /** Keyboard key (0-9) that picks the tag in the tag search. */
  shortcut: z.string().nullish(),
});

/** A species from the species catalog. */
export const SpeciesInfoSchema = z.object({
  id: z.number().int(),
  scientific_name: z.string(),
  name_de: z.string().default(""),
  group_id: z.number().int().nullish(),
});

/** Tag with database id and species, used for tag management. */
export const TagDetailSchema = z.object({
  id: z.number().int(),
  key: z.string(),
  value: z.string(),
  group_id: z.number().int().nullish(),
  species: SpeciesInfoSchema.nullish(),
  shortcut: z.string().nullish(),
});

/** A taxon group of tags, e.g. Bat or Bird. */
export const TagGroupSchema = z.object({
  id: z.number().int(),
  name: z.string(),
  project_keywords: z.array(z.string()).default([]),
  tag_count: z.number().int().default(0),
});

/** A curated, named list of tags, e.g. "German Bats". */
export const TagPresetSchema = z.object({
  id: z.number().int(),
  name: z.string(),
  description: z.string().default(""),
  group_id: z.number().int().nullish(),
  created_by_id: z.string().uuid().nullish(),
  tags: z.array(TagDetailSchema).default([]),
});

export const TagScopeSchema = z.enum(["auto", "group", "preset", "all"]);

/** The group or preset that decides which tags a project shows. */
export const ProjectTagScopeSchema = z.object({
  scope: TagScopeSchema,
  group: TagGroupSchema.nullish(),
  preset: TagPresetSchema.nullish(),
});

type Tag = z.infer<typeof TagSchema>;

export const FeatureSchema = z.object({
  name: z.string(),
  value: z.number(),
});

/** Confidence statistics of one tag over the sound events of a task. */
export const SoundEventTagStatsSchema = z.object({
  key: z.string(),
  value: z.string(),
  count: z.number().int(),
  median_confidence: z.number().nullish(),
  max_confidence: z.number().nullish(),
});

type SoundEventTagStats = z.infer<typeof SoundEventTagStatsSchema>;

// Base schema without circular reference
const NoteBaseSchema = z.object({
  id: z.number().int().positive(),
  message: z.string(),
  is_issue: z.boolean(),
  annotation_task_id: z.number().int().positive(),
  created_by_id: z.string().uuid(),
  created_by: UserSchema.nullish(),
  created_on: z.coerce.date(),
});

// Type inferred from base schema
type NoteBase = z.infer<typeof NoteBaseSchema>;

// Full type with circular reference
type Note = NoteBase & {
  annotation_task?: AnnotationTask | null;
};

// Full schema with circular reference and explicit type annotation
export const NoteSchema: z.ZodType<Note> = z.object({
  id: z.number().int().positive(),
  message: z.string(),
  is_issue: z.boolean(),
  annotation_task_id: z.number().int().positive(),
  created_by_id: z.string().uuid(),
  created_by: UserSchema.nullish(),
  annotation_task: z.lazy(() => AnnotationTaskSchema).nullish(),
  created_on: z.coerce.date(),
}) as z.ZodType<Note>;

export const TimeStringSchema = z.string().regex(/^\d{2}:\d{2}:\d{2}(\.\d+)?$/);

// Base schema without circular reference
const RecordingBaseSchema = z.object({
  id: z.number().int().positive(),
  hash: z.string(),
  path: z.string(),
  date: z.coerce.date().nullish(),
  time: TimeStringSchema.nullish(),
  latitude: z.number().nullish(),
  longitude: z.number().nullish(),
  time_expansion: z.number().default(1),
  duration: z.number(),
  channels: z.number().int(),
  samplerate: z.number().int(),
  rights: z.string().nullish(),
  /** Signed token for the audio stream URL (sonari#148). */
  stream_token: z.string().nullish(),
  tags: z.array(TagSchema).optional(),
  features: z.array(FeatureSchema).optional(),
  created_on: z.coerce.date(),
});

// Type inferred from base schema
type RecordingBase = z.infer<typeof RecordingBaseSchema>;

// Full type with circular reference
type Recording = RecordingBase & {
  annotation_tasks?: AnnotationTask[];
};

// Full schema with circular reference and explicit type annotation
export const RecordingSchema: z.ZodType<Recording> = z.object({
  id: z.number().int().positive(),
  hash: z.string(),
  path: z.string(),
  date: z.coerce.date().nullish(),
  time: TimeStringSchema.nullish(),
  latitude: z.number().nullish(),
  longitude: z.number().nullish(),
  time_expansion: z.number().default(1),
  duration: z.number(),
  channels: z.number().int(),
  samplerate: z.number().int(),
  rights: z.string().nullish(),
  stream_token: z.string().nullish(),
  tags: z.array(TagSchema).nullish(),
  features: z.array(FeatureSchema).nullish(),
  annotation_tasks: z.array(z.lazy(() => AnnotationTaskSchema)).nullish(),
  created_on: z.coerce.date(),
}) as z.ZodType<Recording>;


export const DatasetSchema = z.object({
  id: z.number().int().positive(),
  name: z.string(),
  description: z.string(),
  audio_dir: z.string(),
  recording_count: z.number().int().default(0),
  recordings: z.array(RecordingSchema).nullish(),
  created_on: z.coerce.date(),
});

export const GeometryTypeSchema = z.enum([
  "TimeStamp",
  "TimeInterval",
  "BoundingBox",
  "Point",
  "LineString",
  "Polygon",
  "MultiPoint",
  "MultiLineString",
  "MultiPolygon",
]);

export const TimeStampSchema = z.object({
  type: z.literal("TimeStamp"),
  coordinates: z.number(),
});

export const TimeIntervalSchema = z.object({
  type: z.literal("TimeInterval"),
  coordinates: z.array(z.number()),
});

export const BoundingBoxSchema = z.object({
  type: z.literal("BoundingBox"),
  coordinates: z.array(z.number()),
});

export const PointSchema = z.object({
  type: z.literal("Point"),
  coordinates: z.array(z.number()),
});

export const LineStringSchema = z.object({
  type: z.literal("LineString"),
  coordinates: z.array(z.array(z.number())),
});

export const PolygonSchema = z.object({
  type: z.literal("Polygon"),
  coordinates: z.array(z.array(z.array(z.number()))),
});

export const MultiPointSchema = z.object({
  type: z.literal("MultiPoint"),
  coordinates: z.array(z.array(z.number())),
});

export const MultiLineStringSchema = z.object({
  type: z.literal("MultiLineString"),
  coordinates: z.array(z.array(z.array(z.number()))),
});

export const MultiPolygonSchema = z.object({
  type: z.literal("MultiPolygon"),
  coordinates: z.array(z.array(z.array(z.array(z.number())))),
});

export const GeometrySchema = z.discriminatedUnion("type", [
  TimeStampSchema,
  TimeIntervalSchema,
  BoundingBoxSchema,
  PointSchema,
  LineStringSchema,
  PolygonSchema,
  MultiPointSchema,
  MultiLineStringSchema,
  MultiPolygonSchema,
]);

export const StageSchema = z.enum(["detector", "species_list", "passes"]);

/** Where a tag that shows on a sound event comes from, and its markers (sonari#152). */
export const TagSourceSchema = z.object({
  key: z.string(),
  value: z.string(),
  source_class: z.enum(["detector", "species_list", "passes", "human", "rejected"]),
  /** A species-list or pass label that differs from the detector label */
  differs_from_detector: z.boolean().optional().default(false),
  /** A human label that hides a model label of its key */
  overrides_model: z.boolean().optional().default(false),
  /** The postprocess revision that wrote the model label; pass ids hold only within one */
  revision_id: z.number().int().nullish(),
});

/** The model's confidence in a tag that shows on a sound event (link confidence, sonari#150). */
export const TagConfidenceSchema = z.object({
  key: z.string(),
  value: z.string(),
  confidence: z.number(),
});

// Base schema without circular reference
const SoundEventAnnotationBaseSchema = z.object({
  id: z.number().int().positive(),
  annotation_task_id: z.number().int().positive(),
  recording_id: z.number().int().positive(),
  geometry_type: GeometryTypeSchema,
  geometry: GeometrySchema,
  created_by_id: z.string().uuid(),
  tags: z.array(TagSchema).nullish(),
  tag_confidences: z.array(TagConfidenceSchema).nullish(),
  tag_sources: z.array(TagSourceSchema).nullish(),
  /** Bat passes stage: the call belongs to no pass (its species comes from the species list) */
  no_pass: z.boolean().nullish(),
  features: z.array(FeatureSchema).nullish(),
  recording: RecordingSchema.nullish(),
  created_by: UserSchema.nullish(),
  created_on: z.coerce.date(),
});

// Type inferred from base schema
type SoundEventAnnotationBase = z.infer<typeof SoundEventAnnotationBaseSchema>;

// Full type with circular reference
type SoundEventAnnotation = SoundEventAnnotationBase & {
  annotation_task?: AnnotationTask | null;
};

// Full schema with circular reference and explicit type annotation
export const SoundEventAnnotationSchema: z.ZodType<SoundEventAnnotation> = z.object({
  id: z.number().int().positive(),
  annotation_task_id: z.number().int().positive(),
  recording_id: z.number().int().positive(),
  geometry_type: GeometryTypeSchema,
  geometry: GeometrySchema,
  created_by_id: z.string().uuid(),
  tags: z.array(TagSchema).nullish(),
  tag_confidences: z.array(TagConfidenceSchema).nullish(),
  tag_sources: z.array(TagSourceSchema).nullish(),
  /** Bat passes stage: the call belongs to no pass (its species comes from the species list) */
  no_pass: z.boolean().nullish(),
  features: z.array(FeatureSchema).nullish(),
  annotation_task: z.lazy(() => AnnotationTaskSchema).nullish(),
  recording: RecordingSchema.nullish(),
  created_by: UserSchema.nullish(),
  created_on: z.coerce.date(),
}) as z.ZodType<SoundEventAnnotation>;

export const AnnotationStatusSchema = z.enum([
  "assigned",
  "verified",
  "rejected",
  "completed",
]);

export const AnnotationStatusBadgeSchema = z.object({
  state: AnnotationStatusSchema,
  user: UserSchema.nullish(),
  created_on: z.coerce.date(),
});

export const AnnotationProjectSchema = z.object({
  id: z.number().int().positive(),
  name: z.string(),
  description: z.string(),
  annotation_instructions: z.string().nullish(),
  is_guided_tour: z.boolean().optional().default(false),
  guided_tour_owner_user_id: z.string().uuid().nullish(),
  guided_tour_variant: z.enum(["bird", "bat"]).nullish(),
  tag_scope: TagScopeSchema.optional().default("auto"),
  tag_group_id: z.number().int().nullish(),
  tag_preset_id: z.number().int().nullish(),
  created_on: z.coerce.date(),
  /** Detector that created the project, from ecohub's project name */
  detector: z.string().nullish(),
  /** False for detectors whose sound events are classifier windows (birdedge), not call boxes */
  has_call_boxes: z.boolean().optional().default(true),
  /** Stage whose model labels the project shows when the user picks none (sonari#151) */
  default_stage: StageSchema.optional().default("passes"),
  /** The project holds species-list or pass labels: the views offer a stage switch */
  has_stages: z.boolean().optional().default(false),
});

// Base schema without circular reference
const AnnotationTaskBaseSchema = z.object({
  id: z.number().int().positive(),
  annotation_project_id: z.number().int().positive(),
  recording_id: z.number().int().positive(),
  start_time: z.number(),
  end_time: z.number(),
  annotation_project: AnnotationProjectSchema.nullish(),
  tags: z.array(TagSchema).nullish(),
  sound_event_tags: z.array(TagSchema).nullish(),
  sound_event_tag_stats: z.array(SoundEventTagStatsSchema).nullish(),
  features: z.array(FeatureSchema).nullish(),
  status_badges: z.array(AnnotationStatusBadgeSchema).nullish(),
  created_on: z.coerce.date(),
});

// Type inferred from base schema
type AnnotationTaskBase = z.infer<typeof AnnotationTaskBaseSchema>;

// Full type with circular reference
type AnnotationTask = AnnotationTaskBase & {
  recording?: Recording | null;
  sound_event_annotations?: SoundEventAnnotation[] | null;
  sound_event_tags?: Tag[] | null;
  sound_event_tag_stats?: SoundEventTagStats[] | null;
  notes?: Note[] | null;
};

// Full schema with circular reference and explicit type annotation
export const AnnotationTaskSchema: z.ZodType<AnnotationTask> = z.object({
  id: z.number().int().positive(),
  annotation_project_id: z.number().int().positive(),
  recording_id: z.number().int().positive(),
  start_time: z.number(),
  end_time: z.number(),
  annotation_project: AnnotationProjectSchema.nullish(),
  recording: RecordingSchema.nullish(),
  sound_event_annotations: z.array(z.lazy(() => SoundEventAnnotationSchema)).nullish(),
  tags: z.array(TagSchema).nullish(),
  sound_event_tags: z.array(TagSchema).nullish(),
  sound_event_tag_stats: z.array(SoundEventTagStatsSchema).nullish(),
  notes: z.array(z.lazy(() => NoteSchema)).nullish(),
  features: z.array(FeatureSchema).nullish(),
  status_badges: z.array(AnnotationStatusBadgeSchema).nullish(),
  created_on: z.coerce.date(),
}) as z.ZodType<AnnotationTask>;


export const IntervalSchema = z.object({
  min: z.number(),
  max: z.number(),
});

export const SpectrogramWindowSchema = z.object({
  time: IntervalSchema,
  freq: IntervalSchema,
});

export const SpectrogramParametersSchema = z
  .object({
    resample: z.boolean().default(false),
    auto_stft: z.boolean().default(true),
    samplerate: z.coerce
      .number()
      .positive()
      .int()
      .gte(MIN_SAMPLERATE)
      .lte(MAX_SAMPLERATE)
      .optional(),
    low_freq: z.coerce.number().positive().optional(),
    high_freq: z.coerce.number().positive().optional(),
    filter_order: z.coerce
      .number()
      .positive()
      .int()
      .default(DEFAULT_FILTER_ORDER),
    window_size_samples: z.coerce
      .number()
      .int()
      .positive()
      .default(DEFAULT_WINDOW_SIZE_SAMPLES),
    overlap_percent: z.coerce
      .number()
      .positive()
      .default(DEFAULT_OVERLAP_PERCENT),
    window: z.string().default(DEFAULT_WINDOW),
    /** Caps the time columns by widening the hop; used by small previews */
    max_columns: z.coerce.number().int().positive().optional(),
    scale: z.enum(["amplitude", "power", "dB"]).default(DEFAULT_SCALE),
    clamp: z.boolean().default(true),
    min_dB: z.coerce.number().nonpositive().gte(MIN_DB).default(-140),
    max_dB: z.coerce.number().nonpositive().gte(MIN_DB).default(0),
    normalize: z.boolean().default(false),
    channel: z.coerce.number().nonnegative().int().default(0),
    mix_channels: z.boolean().default(false),
    pcen: z.boolean().default(false),
    cmap: z.string().default(DEFAULT_CMAP),
    gamma: z.coerce.number().positive().default(2),
    /** Caps the image height (downscaled server side); used by small previews */
    max_rows: z.coerce.number().int().positive().optional(),
    /** Request a lossy (JPEG) image: much smaller, fine for previews */
    lossy: z.boolean().optional(),
    /** Lowest and highest frequency (Hz) in the image: the server crops it to that band */
    min_freq: z.coerce.number().nonnegative().optional(),
    max_freq: z.coerce.number().nonnegative().optional(),
    freqLines: z
      .array(z.coerce.number().int().nonnegative())
      .default([]),
    time_zoom_automatic: z.boolean().default(true),
    time_zoom_duration_seconds: z.coerce.number().gte(0.01).optional(),
  })
  .refine(
    (data) => {
      if (data.low_freq == null || data.high_freq == null) return true;
      return data.low_freq < data.high_freq;
    },
    {
      message: "low_freq must be less than high_freq",
      path: ["low_freq"],
    },
  )
  .refine(
    (data) => {
      return data.min_dB < data.max_dB;
    },
    {
      message: "min_dB must be less than max_dB",
      path: ["min_dB"],
    },
  );

export const NumberFilterSchema = z.object({
  gt: z.number().optional(),
  lt: z.number().optional(),
  is_null: z.boolean().optional(),
});

export const IntegerFilterSchema = z.object({
  gt: z.number().int().optional(),
  lt: z.number().int().optional(),
  ge: z.number().int().optional(),
  eq: z.number().int().optional(),
  le: z.number().int().optional(),
  is_null: z.boolean().optional(),
});

export const FloatEqFilterSchema = z.object({
  eq: z.number(),
});

export const StringFilterSchema = z.object({
  eq: z.string().optional(),
  has: z.string().optional(),
});

export const DateFilterSchema = z.object({
  before: z.coerce.date().optional(),
  on: z.coerce.date().optional(),
  after: z.coerce.date().optional(),
  is_null: z.boolean().optional(),
});

export const TimeFilterSchema = z.object({
  before: TimeStringSchema.optional(),
  after: TimeStringSchema.optional(),
  is_null: z.boolean().optional(),
});
