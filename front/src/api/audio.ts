import { AxiosInstance, type AxiosResponse } from "axios";
import { z } from "zod";

import type { Recording } from "@/types";
import { filenameFromContentDisposition } from "@/utils/contentDisposition";

const DEFAULT_ENDPOINTS = {
  download: "/api/v1/audio/download/",
  stream: "/api/v1/audio/stream/",
};

const IntervalSchema = z
  .object({
    min: z.number(),
    max: z.number(),
  })
  .refine((data) => data.min < data.max, {
    message: "min must be less than max",
    path: ["min"],
  });

type Interval = z.input<typeof IntervalSchema>;

const AudioParametersSchema = z
  .object({
    resample: z.boolean().default(false),
    samplerate: z.number().positive().int().optional(),
    low_freq: z.number().positive().optional(),
    high_freq: z.number().positive().optional(),
    filter_order: z.number().positive().int().default(5),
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
  );

type AudioParameters = z.input<typeof AudioParametersSchema>;

const DEFAULT_AUDIO_PARAMETERS: AudioParameters = {
  resample: false,
};

export function registerAudioAPI(
  instance: AxiosInstance,
  endpoints: typeof DEFAULT_ENDPOINTS = DEFAULT_ENDPOINTS
) {
  function getStreamUrl({
    recording,
    speed = 1,
    startTime,
    endTime,
    channel,
  }: {
    recording: Recording;
    speed?: number;
    /** Only this channel (mono); omitted: every channel (stereo). */
    channel?: number | null;
    startTime?: number;
    endTime?: number;
  }) {
    // Get url
    const params: Record<string, string> = {
      recording_id: recording.id.toString(),
    };

    if (speed != null) {
      params["speed"] = speed.toString();
    }
    if (startTime != null) {
      params["start_time"] = startTime.toString();
    }
    if (endTime != null) {
      params["end_time"] = endTime.toString();
    }
    if (channel != null) {
      params["channel"] = channel.toString();
    }
    // An <audio src> can't send the Authorization header: the recording's signed
    // token authorizes the stream instead (sonari#148).
    if (recording.stream_token != null) {
      params["token"] = recording.stream_token;
    }

    const urlparams = new URLSearchParams(params);
    return `${instance.defaults.baseURL}${endpoints.stream}?${urlparams}`;
  }

  function getDownloadUrl({
    recording,
    segment,
    parameters = DEFAULT_AUDIO_PARAMETERS,
  }: {
    recording: Recording;
    segment?: Interval;
    parameters?: AudioParameters;
  }) {
    // Validate parameters
    const parsed_params = AudioParametersSchema.parse(parameters);

    if (segment != null) {
      segment = IntervalSchema.parse(segment);
    }

    // Construct query
    const query = {
      recording_id: recording.id,
      start_time: segment?.min,
      end_time: segment?.max,
      ...parsed_params,
    };

    const params = new URLSearchParams(
      Object.fromEntries(
        Object.entries(query)
          .filter(([_, value]) => value != null)
          .map(([key, value]) => [key, value?.toString() || ""]),
      ),
    );

    return `${instance.defaults.baseURL}${endpoints.download}?${params}`;
  }

  function extractFilenameFromResponse(
    response: AxiosResponse,
    defaultFilename: string,
  ): string {
    return (
      filenameFromContentDisposition(response.headers["content-disposition"]) ??
      defaultFilename
    );
  }

  async function downloadRecording({
    recording,
    segment,
    parameters = DEFAULT_AUDIO_PARAMETERS,
  }: {
    recording: Recording;
    segment?: Interval;
    parameters?: AudioParameters;
  }): Promise<{ blob: Blob; filename: string }> {
    const parsed_params = AudioParametersSchema.parse(parameters);

    if (segment != null) {
      segment = IntervalSchema.parse(segment);
    }

    const query = {
      recording_id: recording.id,
      start_time: segment?.min,
      end_time: segment?.max,
      ...parsed_params,
    };

    const params = new URLSearchParams(
      Object.fromEntries(
        Object.entries(query)
          .filter(([_, value]) => value != null)
          .map(([key, value]) => [key, value?.toString() || ""]),
      ),
    );

    const response = await instance.get(`${endpoints.download}?${params}`, {
      responseType: "blob",
    });

    const defaultFilename =
      recording.path.split(/[/\\]/).pop() ?? `recording-${recording.id}.wav`;
    const filename = extractFilenameFromResponse(response, defaultFilename);
    const blob = new Blob([response.data], {
      type: response.headers["content-type"] || "application/octet-stream",
    });

    return { blob, filename };
  }

  return {
    getDownloadUrl,
    getStreamUrl,
    downloadRecording,
  } as const;
}
