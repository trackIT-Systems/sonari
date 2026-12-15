import { z } from "zod";

import {
  AnnotationProjectSchema,
  AnnotationStatusBadgeSchema,
  AnnotationStatusSchema,
  AnnotationTaskSchema,
  BoundingBoxSchema,
  DatasetSchema,
  FeatureSchema,
  SoundEventTagStatsSchema,
  FloatEqFilterSchema,
  GeometrySchema,
  GeometryTypeSchema,
  IntervalSchema,
  LineStringSchema,
  MultiLineStringSchema,
  MultiPointSchema,
  MultiPolygonSchema,
  NoteSchema,
  NumberFilterSchema,
  PointSchema,
  PolygonSchema,
  RecordingSchema,
  SoundEventAnnotationSchema,
  SpectrogramParametersSchema,
  SpectrogramWindowSchema,
  TagSchema,
  TagDetailSchema,
  SpeciesInfoSchema,
  SpeciesTagsSchema,
  TagGroupSchema,
  TagPresetSchema,
  TagScopeSchema,
  ProjectTagScopeSchema,
  TimeIntervalSchema,
  TimeStampSchema,
  UserSchema,
} from "@/schemas";

export type User = z.infer<typeof UserSchema>;

/** How a user sees bat species: taxonomy code, scientific, German or English name. */
export type SpeciesDisplay = User["species_display"];

export type Tag = z.infer<typeof TagSchema>;

export type TagDetail = z.infer<typeof TagDetailSchema>;

export type SpeciesInfo = z.infer<typeof SpeciesInfoSchema>;

export type SpeciesTags = z.infer<typeof SpeciesTagsSchema>;

export type TagGroup = z.infer<typeof TagGroupSchema>;

export type TagPreset = z.infer<typeof TagPresetSchema>;

export type TagScope = z.infer<typeof TagScopeSchema>;

export type ProjectTagScope = z.infer<typeof ProjectTagScopeSchema>;

export type Feature = z.infer<typeof FeatureSchema>;
export type SoundEventTagStats = z.infer<typeof SoundEventTagStatsSchema>;

export type Note = z.infer<typeof NoteSchema>;

export type Recording = z.infer<typeof RecordingSchema>;

export type Dataset = z.infer<typeof DatasetSchema>;

export type GeometryType = z.infer<typeof GeometryTypeSchema>;

export type TimeStamp = z.infer<typeof TimeStampSchema>;

export type TimeInterval = z.infer<typeof TimeIntervalSchema>;

export type BoundingBox = z.infer<typeof BoundingBoxSchema>;

export type Point = z.infer<typeof PointSchema>;

export type LineString = z.infer<typeof LineStringSchema>;

export type Polygon = z.infer<typeof PolygonSchema>;

export type MultiPoint = z.infer<typeof MultiPointSchema>;

export type MultiLineString = z.infer<typeof MultiLineStringSchema>;

export type MultiPolygon = z.infer<typeof MultiPolygonSchema>;

export type Geometry = z.infer<typeof GeometrySchema>;

export type SoundEventAnnotation = z.infer<typeof SoundEventAnnotationSchema>;

export type AnnotationStatus = z.infer<typeof AnnotationStatusSchema>;

export type AnnotationStatusBadge = z.infer<typeof AnnotationStatusBadgeSchema>;

export type AnnotationTask = z.infer<typeof AnnotationTaskSchema>;

export type AnnotationTaskIndex = {
  id: number;
  recording_id: number;
  start_time: number;
};

export type AnnotationTaskStats = {
  total: number;
  done_count: number;
  verified_count: number;
  rejected_count: number;
  completed_count: number;
  pending_count: number;
  assigned_count: number;
};

/** One night (noon to noon local time) and how many tasks it holds. */
export type AnnotationTaskNightTotal = {
  /** Date of the night's evening ("YYYY-MM-DD"); null without a recording date */
  night: string | null;
  total: number;
};

/** The tasks of one night (noon to noon local time) with their status counts. */
export type AnnotationTaskNight = AnnotationTaskStats & {
  /** Date of the night's evening ("YYYY-MM-DD"); null without a recording date */
  night: string | null;
};

export type AnnotationProject = z.infer<typeof AnnotationProjectSchema>;

export type Position = {
  time: number;
  freq: number;
};

export type Pixel = {
  x: number;
  y: number;
};

export type Coordinates = number[];

export type Box = [number, number, number, number];

export type Dimensions = {
  width: number;
  height: number;
};

export type WaveformWindow = {
  time: { min: number; max: number };
};

export type Interval = z.infer<typeof IntervalSchema>;

export type SpectrogramWindow = z.infer<typeof SpectrogramWindowSchema>;

export type SpectrogramParameters = z.infer<typeof SpectrogramParametersSchema>;

type JSONValue = string | number | boolean | JSONObject | JSONArray;

interface JSONObject {
  [x: string]: JSONValue;
}

type JSONArray = Array<JSONValue>;

export type NumberFilter = z.input<typeof NumberFilterSchema>;

export type FloatEqFilter = z.input<typeof FloatEqFilterSchema>;
