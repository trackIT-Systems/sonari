import { useCallback, useMemo, useState, useRef, useEffect } from "react";

import api from "@/app/api";
import useAudioKeyShortcuts from "@/hooks/audio/useAudioKeyShortcuts";
import { emitGuidedTourEvent } from "@/components/workshop/guidedTour/events";

import type { Recording } from "@/types";

export type PlayerControls = {
  play: () => void;
  pause: () => void;
  stop: () => void;
  seek: (time: number) => void;
  setVolume: (volume: number) => void;
  setSpeed: (speed: number) => void;
  setTime: (time: number) => void;
  toggleLoop: () => void;
  togglePlay: () => void;
  toggleAutoplay: () => void;
};

export type SpeedOption = {
  label: string;
  value: number;
};

export type PlayerState = {
  startTime: number;
  endTime: number;
  volume: number;
  currentTime: number;
  speed: number;
  loop: boolean;
  isPlaying: boolean;
  speedOptions: SpeedOption[];
  autoplay: boolean;
};

const LOWEST_SAMPLE_RATE = 8000;
/**
 * Publish the playhead every n-th animation frame while playing: each update
 * re-renders and redraws the spectrogram and the waveform.
 */
const PLAYHEAD_FRAME_STRIDE = 2;
const HIGHTEST_SAMPLE_RATE = 96000;
/**
 * How far `playbackRate` may take the loaded stream from its own speed.
 * Gecko mutes audio outside 0.25x to 4x; beyond that the stream is reloaded
 * at the new speed instead.
 */
const MAX_RATE_FACTOR = 4;

const ALL_SPEED_OPTIONS: SpeedOption[] = [
  { label: "0.1x", value: 0.1 },
  { label: "0.25x", value: 0.25 },
  { label: "0.5x", value: 0.5 },
  { label: "0.75x", value: 0.75 },
  { label: "1.2x", value: 1.2 },
  { label: "1x", value: 1 },
  { label: "1.5x", value: 1.5 },
  { label: "1.75x", value: 1.75 },
  { label: "2x", value: 2 },
  { label: "3x", value: 3 },
];

/**
 * The stream URL without its signed token (sonari#148). The token is renewed every hour,
 * so a refetched recording brings a new one; only the rest of the URL decides whether
 * the audio has to be reloaded.
 */
export function streamSourceKey(url: string): string {
  const [base, query = ""] = url.split("?", 2);
  const params = new URLSearchParams(query);
  params.delete("token");
  const rest = params.toString();
  return rest ? `${base}?${rest}` : base;
}

function getDefaultSpeedOption(recording: Recording): SpeedOption {
  // If sample rate is above 96000, default to 0.1x, otherwise use 1x
  const defaultSpeed = recording.samplerate > HIGHTEST_SAMPLE_RATE ? 0.1 : 1;
  return ALL_SPEED_OPTIONS.find((option) => option.value === defaultSpeed) || ALL_SPEED_OPTIONS[0];
}

export default function useAudio({
  recording,
  endTime,
  startTime = 0,
  speed: initialSpeed,
  channel = null,
  withShortcuts = true,
  withAutoplay,
  onWithAutoplayChange,
}: {
  recording: Recording;
  /**
   * Channel to play, matching the spectrogram; null plays every channel
   * (stereo for a two-channel recording, e.g. with mixed channels).
   */
  channel?: number | null;
  withShortcuts?: boolean;
  withAutoplay: boolean;
  onWithAutoplayChange: () => void;
} & Partial<PlayerState>): PlayerState & PlayerControls {
  // Lazily create the element once; `useRef(new Audio())` would construct a
  // throwaway element on every render (i.e. every animation frame while playing).
  const audio = useRef<HTMLAudioElement>(null as unknown as HTMLAudioElement);
  if (audio.current == null) {
    audio.current = new Audio();
  }

  const speedOptions = useMemo(() => ALL_SPEED_OPTIONS, []);
  const defaultSpeedOption = useMemo(
    () => getDefaultSpeedOption(recording),
    [recording],
  );

  const [speed, setSpeed] = useState<number>(
    initialSpeed || defaultSpeedOption.value,
  );
  // The speed the stream is loaded at: the server time-expands the audio by
  // rewriting the sample rate. Speed changes near it only change the
  // element's playback rate, which is instant; reloading the stream discards
  // the buffer and waits for several range requests before playing again.
  // All element times are stream times, i.e. recording time / sourceSpeed.
  const [sourceSpeed, setSourceSpeed] = useState<number>(speed);
  const [time, setTime] = useState<number>(startTime);
  const [loop, setLoop] = useState<boolean>(false);
  const [volume, setVolume] = useState<number>(1);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);

  useEffect(() => {
    if (isPlaying) emitGuidedTourEvent("playback-started");
  }, [isPlaying]);

  const prevSpeedRef = useRef(speed);
  useEffect(() => {
    if (speed === prevSpeedRef.current) return;
    prevSpeedRef.current = speed;
    emitGuidedTourEvent("playback-speed-changed");
  }, [speed]);

  // Store the actual playback bounds (what segment should be played)
  const playbackStartTime = startTime;
  const playbackEndTime = endTime || recording.duration;

  // Full audio URL - download entire recording once
  const fullAudioUrl = useMemo(() => {
    return api.audio.getStreamUrl({
      recording,
      speed: sourceSpeed,
      channel,
      // Don't specify startTime/endTime to get the full audio
    });
  }, [recording, sourceSpeed, channel]);
  const sourceKey = useMemo(() => streamSourceKey(fullAudioUrl), [fullAudioUrl]);
  const fullAudioUrlRef = useRef(fullAudioUrl);
  fullAudioUrlRef.current = fullAudioUrl;

  const stopAudio = useCallback((audio: HTMLAudioElement, startTime: number) => {
    audio.pause();
    // Don't reset currentTime to 0, reset to the segment start
    audio.currentTime = startTime / sourceSpeed;
    setTime(startTime);
    setIsPlaying(false);
  }, [sourceSpeed]);

  // Autoplay is read through a ref so toggling it does not re-seek the audio.
  const withAutoplayRef = useRef(withAutoplay);
  withAutoplayRef.current = withAutoplay;

  /** What the element was last loaded with, to tell a speed change apart. */
  const loadedRef = useRef<{
    /** The stream URL without its token. */
    url: string;
    recordingId: number;
    sourceSpeed: number;
    channel: number | null;
    start: number;
    end: number;
  } | null>(null);

  // Load the source and seek to the segment start. Only runs when the audio
  // file, the speed or the segment changes, never for loop/volume/autoplay
  // toggles, which previously restarted playback from the segment start.
  useEffect(() => {
    const { current } = audio;
    const prev = loadedRef.current;

    // Speed and channel are part of the URL (the server time-expands the
    // audio and picks the channel), so changing them reloads the source. Keep
    // the position and keep playing: stopping and jumping back to the segment
    // start felt like a restart.
    const reloadInPlace =
      prev != null &&
      prev.recordingId === recording.id &&
      (prev.sourceSpeed !== sourceSpeed || prev.channel !== channel) &&
      prev.start === playbackStartTime &&
      prev.end === playbackEndTime;
    const isRecordingChange = prev != null && prev.url !== sourceKey && !reloadInPlace;
    const resumeAt = reloadInPlace ? current.currentTime * prev.sourceSpeed : null;
    const wasPlaying = reloadInPlace && !current.paused;

    // Compare with what was loaded, not with `current.src`: the element
    // stores an absolute URL, the API may build a relative one, and then every
    // segment change (e.g. selecting a sound event) re-downloaded the stream.
    if (prev?.url !== sourceKey) {
      if (isRecordingChange) {
        current.pause();
        setIsPlaying(false);
      }

      current.preload = "auto";
      current.src = fullAudioUrlRef.current;
      current.load();
    }
    loadedRef.current = {
      url: sourceKey,
      recordingId: recording.id,
      sourceSpeed,
      channel,
      start: playbackStartTime,
      end: playbackEndTime,
    };

    const position =
      resumeAt != null && resumeAt >= playbackStartTime && resumeAt < playbackEndTime
        ? resumeAt
        : playbackStartTime;
    current.currentTime = position / sourceSpeed;
    setTime(position);

    if (wasPlaying) {
      current.play().then(() => setIsPlaying(true)).catch(() => setIsPlaying(false));
    } else if (withAutoplayRef.current && !isRecordingChange && !reloadInPlace) {
      current.play().then(() => setIsPlaying(true)).catch(() => {});
    }
  }, [sourceKey, recording.id, sourceSpeed, channel, playbackStartTime, playbackEndTime]);

  // The rest of the speed. Without pitch preservation a slower rate also
  // lowers the pitch, like the server's time expansion. Loading a source
  // resets `playbackRate` to `defaultPlaybackRate`, so set both.
  useEffect(() => {
    const current = audio.current as HTMLAudioElement & {
      webkitPreservesPitch?: boolean;
      mozPreservesPitch?: boolean;
    };
    current.preservesPitch = false;
    current.webkitPreservesPitch = false;
    current.mozPreservesPitch = false;
    const rate = speed / sourceSpeed;
    current.defaultPlaybackRate = rate;
    current.playbackRate = rate;
  }, [speed, sourceSpeed]);

  useEffect(() => {
    audio.current.volume = volume;
  }, [volume]);

  // Track playback position. Segment looping is handled here rather than with
  // the native `loop` flag, which only loops at the end of the whole file.
  useEffect(() => {
    const { current } = audio;
    current.loop = false;

    let timer: number | undefined;
    // Every time update re-renders and redraws the spectrogram and the
    // waveform, so publish the playhead only every few frames (the first one
    // right away). Reaching the end is still checked on every frame.
    let framesSincePublish = PLAYHEAD_FRAME_STRIDE;

    const cancel = () => {
      if (timer != null) cancelAnimationFrame(timer);
      timer = undefined;
    };

    const finish = () => {
      cancel();
      if (loop) {
        current.currentTime = playbackStartTime / sourceSpeed;
        setTime(playbackStartTime);
        current.play().catch(() => {});
        // `play` fires (and reschedules) only if the element was paused.
        if (timer == null) timer = requestAnimationFrame(updateTime);
        return;
      }
      current.pause();
      setIsPlaying(false);
      // Leave the playhead at the end so the onset line visibly reaches it;
      // pressing play again restarts from the segment start.
      setTime(playbackEndTime);
    };

    const updateTime = () => {
      timer = undefined;
      if (current.paused) return;

      const actualCurrentTime = current.currentTime * sourceSpeed;
      if (actualCurrentTime >= playbackEndTime) {
        finish();
        return;
      }

      framesSincePublish += 1;
      if (framesSincePublish >= PLAYHEAD_FRAME_STRIDE) {
        framesSincePublish = 0;
        setTime(actualCurrentTime);
      }
      timer = requestAnimationFrame(updateTime);
    };

    const onPlay = () => {
      const actualCurrentTime = current.currentTime * sourceSpeed;
      if (actualCurrentTime < playbackStartTime || actualCurrentTime >= playbackEndTime) {
        current.currentTime = playbackStartTime / sourceSpeed;
        setTime(playbackStartTime);
      }
      cancel();
      timer = requestAnimationFrame(updateTime);
    };

    const onPause = () => {
      cancel();
    };

    // The file can end a few ms before the task end time (or `currentTime`
    // can stop short of the duration), so treat `ended` as reaching the end.
    const onEnded = () => {
      finish();
    };

    if (!current.paused) {
      timer = requestAnimationFrame(updateTime);
    }

    current.addEventListener("play", onPlay);
    current.addEventListener("pause", onPause);
    current.addEventListener("error", onPause);
    current.addEventListener("ended", onEnded);

    return () => {
      cancel();
      current.removeEventListener("play", onPlay);
      current.removeEventListener("pause", onPause);
      current.removeEventListener("error", onPause);
      current.removeEventListener("ended", onEnded);
    };
  }, [sourceSpeed, playbackStartTime, playbackEndTime, loop]);

  // Cleanup audio on component unmount
  useEffect(() => {
    const currentAudio = audio.current;
    return () => {
      // Ensure audio is stopped when component unmounts
      currentAudio.pause();
      currentAudio.currentTime = 0;
    };
  }, []);

  // Some browsers return `Promise` on `.play()` and may throw errors
  // if one tries to execute another `.play()` or `.pause()` while that
  // promise is resolving. So we prevent that with this lock.
  // See: https://bugs.chromium.org/p/chromium/issues/detail?id=593273
  let lockPlay = useRef<boolean>(false);

  const handlePlay = useCallback(() => {
    if (lockPlay.current) return;
    
    // Ensure we start from the segment beginning if we're outside bounds
    const actualCurrentTime = audio.current.currentTime * sourceSpeed;
    if (
      audio.current.ended ||
      actualCurrentTime < playbackStartTime ||
      actualCurrentTime >= playbackEndTime
    ) {
      audio.current.currentTime = playbackStartTime / sourceSpeed;
    }
    
    const promise = audio.current.play();
    if (promise) {
      lockPlay.current = true;
      promise
        .then(() => {
          setIsPlaying(true);
          lockPlay.current = false;
        })
        .catch(() => {
          lockPlay.current = false;
        });
    } else {
      setIsPlaying(true);
    }
  }, [playbackStartTime, playbackEndTime, sourceSpeed]);

  const handlePause = useCallback(() => {
    audio.current.pause();
    setIsPlaying(false);
  }, []);

  const handleStop = useCallback(() => {
    stopAudio(audio.current, playbackStartTime);
  }, [playbackStartTime, stopAudio]);

  const handleSetVolume = useCallback((volume: number) => {
    audio.current.volume = volume;
    setVolume(volume);
  }, []);

  const handleSeek = useCallback((time: number) => {
    // Clamp seek time to our playback bounds
    const clampedTime = Math.max(playbackStartTime, Math.min(playbackEndTime, time));
    audio.current.currentTime = clampedTime / sourceSpeed;
    setTime(clampedTime);
  }, [sourceSpeed, playbackStartTime, playbackEndTime]);

  const handleSetSpeed = useCallback((next: number) => {
    setSpeed(next);
    setSourceSpeed((loaded) => {
      const factor = next / loaded;
      return factor >= 1 / MAX_RATE_FACTOR && factor <= MAX_RATE_FACTOR ? loaded : next;
    });
  }, []);

  const handleTogglePlay = useCallback(() => {
    if (isPlaying) {
      handlePause();
    } else {
      handlePlay();
    }
  }, [isPlaying, handlePlay, handlePause]);

  const handleToggleLoop = useCallback(() => {
    setLoop((prev) => !prev);
  }, []);

  useAudioKeyShortcuts({
    onTogglePlay: handleTogglePlay,
    enabled: withShortcuts,
  });

  return {
    startTime: playbackStartTime,
    endTime: playbackEndTime,
    volume,
    currentTime: time,
    speed,
    loop,
    isPlaying,
    speedOptions,
    autoplay: withAutoplay,
    toggleAutoplay: onWithAutoplayChange,
    togglePlay: handleTogglePlay,
    play: handlePlay,
    pause: handlePause,
    stop: handleStop,
    setVolume: handleSetVolume,
    toggleLoop: handleToggleLoop,
    seek: handleSeek,
    setSpeed: handleSetSpeed,
    setTime,
  };
}
