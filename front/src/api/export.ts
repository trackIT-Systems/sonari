import { AxiosInstance } from "axios";

import {
  type AnnotationTaskFilter,
  buildAnnotationTaskFilterQueryParams,
} from "@/api/annotation_tasks";
import type { AnnotationProject } from "@/types";
import { filenameFromContentDisposition } from "@/utils/contentDisposition";

const DEFAULT_ENDPOINTS = {
  multibase: "/api/v1/export/multibase/",
  probat: "/api/v1/export/probat/",
  dump: "/api/v1/export/dump/",
  corrections: "/api/v1/export/corrections/",
  passes: "/api/v1/export/passes/",
  stats: "/api/v1/export/stats/",
  time: "/api/v1/export/time/",
  yearlyActivity: "/api/v1/export/yearly-activity/",
};

interface CommonExportParams {
  annotationProjects: AnnotationProject[];
  tags?: string[];
  statuses?: string[];
  startDate?: string;
  endDate?: string;
}

function buildCommonParams(params: CommonExportParams): URLSearchParams {
  const urlParams = new URLSearchParams();
  
  // Add annotation project IDs
  params.annotationProjects.forEach(project => {
    urlParams.append('annotation_project_ids', project.id.toString());
  });
  
  // Add tags if provided
  if (params.tags && params.tags.length > 0) {
    params.tags.forEach(tag => {
      urlParams.append('tags', tag);
    });
  }
  
  // Add statuses if provided
  if (params.statuses && params.statuses.length > 0) {
    params.statuses.forEach(status => {
      urlParams.append('statuses', status);
    });
  }

  // Add date range if provided
  if (params.startDate) {
    urlParams.append('start_date', params.startDate);
  }
  if (params.endDate) {
    urlParams.append('end_date', params.endDate);
  }

  return urlParams;
}

function extractFilenameFromResponse(response: any, defaultFilename: string): string {
  return (
    filenameFromContentDisposition(response.headers['content-disposition']) ??
    defaultFilename
  );
}

function createBlobFromResponse(response: any, mimeType: string): Blob {
  return new Blob([response.data], { type: mimeType });
}

export function registerExportAPI(
  instance: AxiosInstance,
  endpoints: typeof DEFAULT_ENDPOINTS = DEFAULT_ENDPOINTS
) {
  async function exportMultiBase(
    annotationProjects: AnnotationProject[],
    tags: string[],
    statuses?: string[],
    startDate?: string,
    endDate?: string,
  ): Promise<{ blob: Blob; filename: string }> {
    const params = buildCommonParams({
      annotationProjects,
      tags,
      statuses,
      startDate,
      endDate,
    });

    const response = await instance.get(`${endpoints.multibase}?${params.toString()}`, {
      responseType: 'blob',
      withCredentials: true,
    });

    const filename = extractFilenameFromResponse(response, 'multibase_export.xlsx');
    const blob = createBlobFromResponse(response, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet');

    return { blob, filename };
  }

  async function exportProBat(
    annotationProjects: AnnotationProject[],
    tags?: string[],
    statuses?: string[],
    startDate?: string,
    endDate?: string,
    groupSpecies?: boolean,
    posttriggerMs?: number,
  ): Promise<{ blob: Blob; filename: string }> {
    const params = buildCommonParams({
      annotationProjects,
      tags,
      statuses,
      startDate,
      endDate,
    });

    if (groupSpecies !== undefined) {
      params.append("group_species", groupSpecies.toString());
    }
    if (posttriggerMs !== undefined) {
      params.append("posttrigger_ms", posttriggerMs.toString());
    }

    const response = await instance.get(`${endpoints.probat}?${params.toString()}`, {
      responseType: "blob",
      withCredentials: true,
    });

    const filename = extractFilenameFromResponse(response, "probat_export.csv");
    const blob = createBlobFromResponse(response, "text/csv");

    return { blob, filename };
  }

  function appendAnnotationTaskFilterParams(
    urlParams: URLSearchParams,
    filter?: AnnotationTaskFilter,
  ) {
    if (filter == null) {
      return;
    }
    const filterParams = buildAnnotationTaskFilterQueryParams(filter);
    for (const [key, value] of Object.entries(filterParams)) {
      if (value === undefined || value === null || value === "") {
        continue;
      }
      if (typeof value === "boolean") {
        urlParams.append(key, value ? "true" : "false");
      } else {
        urlParams.append(key, String(value));
      }
    }
  }

  async function exportDump(
    annotationProjects: AnnotationProject[],
    filter?: AnnotationTaskFilter,
  ): Promise<{ blob: Blob; filename: string }> {
    const params = buildCommonParams({
      annotationProjects,
    });
    appendAnnotationTaskFilterParams(params, filter);

    const response = await instance.get(`${endpoints.dump}?${params.toString()}`, {
      responseType: 'blob',
      withCredentials: true,
    });

    const filename = extractFilenameFromResponse(response, 'dump.csv');
    const blob = createBlobFromResponse(response, 'text/csv');

    return { blob, filename };
  }

  /**
   * Corrections of detector predictions in reviewed tasks. ``history`` compares the edit
   * history; ``guano`` reads the GUANO files instead, for edits made before the history.
   */
  async function exportCorrections(
    annotationProjects: AnnotationProject[],
    source: "history" | "guano" = "history",
  ): Promise<{ blob: Blob; filename: string }> {
    const params = buildCommonParams({ annotationProjects });
    params.append("source", source);

    const response = await instance.get(`${endpoints.corrections}?${params.toString()}`, {
      responseType: 'blob',
      withCredentials: true,
    });

    const filename = extractFilenameFromResponse(response, 'corrections.csv');
    const blob = createBlobFromResponse(response, 'text/csv');

    return { blob, filename };
  }

  async function exportPasses(
    annotationProjects: AnnotationProject[],
    tags: string[],
    statuses?: string[],
    eventCount?: number,
    timePeriod?: { type: 'predefined'; value: string } | { type: 'custom'; value: number; unit: string },
    startDate?: string,
    endDate?: string,
    groupSpecies?: boolean,
  ): Promise<{ blob: Blob; filename: string } | { csv_data: string; chart_image: string; filename: string; passes_data: any[] }> {
    const params = buildCommonParams({
      annotationProjects,
      tags,
      statuses,
      startDate,
      endDate,
    });
    
    // Add passes-specific configuration
    if (eventCount !== undefined) {
      params.append('event_count', eventCount.toString());
    }
    
    if (timePeriod) {
      params.append('time_period_type', timePeriod.type);
      if (timePeriod.type === 'predefined') {
        params.append('predefined_period', timePeriod.value);
      } else {
        params.append('custom_period_value', timePeriod.value.toString());
        params.append('custom_period_unit', timePeriod.unit);
      }
    }
    
    if (groupSpecies !== undefined) {
      params.append('group_species', groupSpecies.toString());
    }
    
    const response = await instance.get(`${endpoints.passes}?${params.toString()}`, {
      responseType: 'json',
      withCredentials: true,
    });

    return response.data;
  }

  async function exportStats(
    annotationProjects: AnnotationProject[],
    tags: string[],
    statuses?: string[],
    startDate?: string,
    endDate?: string,
    groupSpecies?: boolean,
  ): Promise<{ blob: Blob; filename: string }> {
    const params = buildCommonParams({
      annotationProjects,
      tags,
      statuses,
      startDate,
      endDate,
    });
    
    if (groupSpecies !== undefined) {
      params.append('group_species', groupSpecies.toString());
    }
  
    const response = await instance.get(`${endpoints.stats}?${params.toString()}`, {
      responseType: 'blob',
      withCredentials: true,
    });

    const filename = extractFilenameFromResponse(response, 'stats_export.csv');
    const blob = createBlobFromResponse(response, response.headers['content-type'] || 'application/octet-stream');

    return { blob, filename };
  }

  async function exportTime(
    annotationProjects: AnnotationProject[],
    tags: string[],
    statuses?: string[],
    timePeriod?: { type: 'predefined'; value: string } | { type: 'custom'; value: number; unit: string },
    startDate?: string,
    endDate?: string,
    groupSpecies?: boolean,
  ): Promise<{ csv_data: string; chart_image: string; filename: string; time_data: any[] }> {
    const params = buildCommonParams({
      annotationProjects,
      tags,
      statuses,
      startDate,
      endDate,
    });
    
    // Add time-specific configuration
    if (timePeriod) {
      params.append('time_period_type', timePeriod.type);
      if (timePeriod.type === 'predefined') {
        params.append('predefined_period', timePeriod.value);
      } else {
        params.append('custom_period_value', timePeriod.value.toString());
        params.append('custom_period_unit', timePeriod.unit);
      }
    }
    
    if (groupSpecies !== undefined) {
      params.append('group_species', groupSpecies.toString());
    }
  
    const response = await instance.get(`${endpoints.time}?${params.toString()}`, {
      responseType: 'json',
      withCredentials: true,
    });

    return response.data;
  }

  async function exportYearlyActivity(
    annotationProjects: AnnotationProject[],
    tags: string[],
    statuses?: string[],
    startDate?: string,
    endDate?: string,
    groupSpecies?: boolean,
  ): Promise<{ csv_data: string; chart_images: string[]; project_names: string[]; filename: string; yearly_activity_data: any[] }> {
    const params = buildCommonParams({
      annotationProjects,
      tags,
      statuses,
      startDate,
      endDate,
    });
    
    if (groupSpecies !== undefined) {
      params.append('group_species', groupSpecies.toString());
    }
  
    const response = await instance.get(`${endpoints.yearlyActivity}?${params.toString()}`, {
      responseType: 'json',
      withCredentials: true,
    });

    return response.data;
  }

  return {
    multibase: exportMultiBase,
    probat: exportProBat,
    dump: exportDump,
    corrections: exportCorrections,
    passes: exportPasses,
    stat: exportStats,
    time: exportTime,
    yearlyActivity: exportYearlyActivity,
  } as const;
}
