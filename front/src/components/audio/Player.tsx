/**
 * The `Player` module contains components related to the audio player,
 * including the main player controls, the slider, and the speed selection
 * dropdown.
 *
 * @module
 * @exports Player
 */
import { Listbox, ListboxButton, ListboxOptions, ListboxOption } from "@headlessui/react";
import classNames from "classnames";
import { useRef, memo } from "react";
import {
  VisuallyHidden,
  mergeProps,
  useFocusRing,
  useNumberFormatter,
  useSlider,
  useSliderThumb,
} from "react-aria";
import { useSliderState } from "react-stately";

import {
  ExpandIcon,
  LoopIcon,
  PauseIcon,
  PlayIcon,
  PlayPauseIcon,
  SpeedIcon,
} from "@/components/icons";

import type {
  PlayerControls,
  PlayerState,
  SpeedOption,
} from "@/hooks/audio/useAudio";
import type { AriaSliderProps, AriaSliderThumbOptions } from "react-aria";
import type { SliderState } from "react-stately";

const COMMON_BUTTON_CLASSES =
  "focus:outline-none focus-visible:ring-4 focus-visible:ring-brand-500/50 rounded-full";

/**
 * Player component represents the audio player.
 *
 * @component
 * @param {object} props - Component properties.
 * @param {PlayerState} props.state - The state of the audio player.
 * @param {PlayerControls} props.controls - The controls for the audio player.
 */
const Player = memo(function Player(props: PlayerState & PlayerControls) {
  const {
    currentTime,
    startTime,
    endTime,
    isPlaying: playing,
    loop,
    speed,
    speedOptions,
    autoplay,
    toggleAutoplay,
    play,
    pause,
    seek,
    toggleLoop,
    setSpeed,
  } = props;
  return (
    <div className="flex flex-row gap-2 items-center px-2 max-w-max rounded-md border border-ink-300 bg-ink-100 dark:border-ink-600 dark:bg-ink-700">
      <button
        type="button"
        className={classNames(
          "text-ink-600 hover:text-ink-800 dark:text-ink-400 dark:hover:text-ink-200",
          COMMON_BUTTON_CLASSES,
        )}
        onClick={() => {
          if (playing) return pause();
          play();
        }}
      >
        {playing ? (
          <PauseIcon className="w-5 h-5" />
        ) : (
          <PlayPauseIcon className="w-5 h-5" />
        )}
      </button>
      <button
        type="button"
        className={classNames(COMMON_BUTTON_CLASSES, {
          "bg-brand-600 text-white hover:bg-brand-700 ring-2 ring-brand-600 ring-offset-1 dark:ring-offset-ink-900":
            loop,
          "dark:text-ink-400 dark:hover:text-ink-200 text-ink-600 hover:text-ink-800":
            !loop,
        })}
        aria-pressed={loop}
        onClick={() => toggleLoop()}
      >
        <LoopIcon className="w-5 h-5" />
      </button>
      <button
        type="button"
        className={classNames(COMMON_BUTTON_CLASSES, {
          "bg-brand-600 text-white hover:bg-brand-700 ring-2 ring-brand-600 ring-offset-1 dark:ring-offset-ink-900":
            autoplay,
          "dark:text-ink-400 dark:hover:text-ink-200 text-ink-600 hover:text-ink-800":
            !autoplay,
        })}
        aria-pressed={autoplay}
        onClick={() => toggleAutoplay()}
        >
          <PlayIcon className="w-5 h-5" />
      </button>
      <PlayerSlider
        label="audio track"
        value={currentTime}
        minValue={startTime}
        maxValue={endTime}
        step={0.01}
        onChange={(value) => seek(value as number)}
      />
      <SelectSpeed
        speed={speed}
        onChange={(value) => setSpeed(value)}
        options={speedOptions}
      />
    </div>
  );
});

export default Player;

/** Taken from https://stackoverflow.com/a/25279399 */
function secondsToTimeStr(seconds?: number): string {
  if (seconds === undefined) return "00:00.000";
  return new Date(1000 * seconds)
    .toISOString()
    .substring(11, 22)
    .replace(/^00:/, "");
}

/**
 * SelectSpeed component represents the speed selection dropdown in the audio
 * player.
 *
 * @component
 * @param {object} props - Component properties.
 * @param {number} props.speed - The selected playback speed.
 * @param {(value: number) => void} props.onChange - Callback function for
 * speed change.
 * @param {SpeedOption[]} props.options - The available speed options.
 */
/**
 * SelectSpeed component represents the speed selection dropdown in the audio
 * player.
 *
 * @component
 * @param {object} props - Component properties.
 * @param {number} props.speed - The selected playback speed.
 * @param {(value: number) => void} props.onChange - Callback function for
 * speed change.
 * @param {SpeedOption[]} props.options - The available speed options.
 */
function SelectSpeed({
  speed,
  onChange,
  options,
}: {
  speed: number;
  onChange: (value: number) => void;
  options: SpeedOption[];
}) {
  return (
    <Listbox value={speed} onChange={onChange}>
      <div className="relative">
        <ListboxButton
          className={classNames(
            COMMON_BUTTON_CLASSES,
            "text-ink-600 hover:text-ink-800 dark:text-ink-400 dark:hover:text-ink-200",
            "flex flex-row items-center w-full pr-7 min-w-16",
          )}
        >
          <SpeedIcon className="w-4 h-4 mr-1" />
          <span className="text-xs font-medium">
            {options.find(opt => opt.value === speed)?.label || `${speed}x`}
          </span>
          <span className="flex absolute inset-y-0 right-0 items-center pr-1 pointer-events-none">
            <ExpandIcon className="w-4 h-4" aria-hidden="true" />
          </span>
        </ListboxButton>
        <ListboxOptions className="absolute top-full mt-1 overflow-auto py-1 w-20 max-h-60 text-base rounded-md ring-1 ring-opacity-5 shadow-lg sm:text-sm focus:outline-none bg-ink-50 ring-ink-900 dark:bg-ink-700 dark:ring-ink-600 z-10 transition ease-in duration-100 data-[closed]:opacity-0">
          {options.map((option) => (
            <ListboxOption
              key={option.value.toString()}
              value={option.value}
              className={({ focus }) =>
                `relative cursor-default select-none p-1 ${focus
                  ? "bg-brand-100 text-brand-900"
                  : "text-ink-900 dark:text-ink-300"
                }`
              }
            >
              {({ selected }) => (
                <>
                  <span
                    className={`block truncate ${selected ? "text-brand-500 font-medium" : "font-normal"
                      }`}
                  >
                    {option.label}
                  </span>
                </>
              )}
            </ListboxOption>
          ))}
        </ListboxOptions>
      </div>
    </Listbox>
  );
}

/**
 * PlayerThumb component represents the slider thumb used in the audio player.
 *
 * @component
 * @param {object} props - Component properties.
 * @param {SliderState} props.state - The state of the slider.
 * @param {AriaSliderThumbOptions} props.props - Additional ARIA slider thumb
 * options.
 */
function PlayerThumb({
  state,
  ...props
}: {
  state: SliderState;
} & Omit<AriaSliderThumbOptions, "inputRef">) {
  let { index, name, trackRef } = props;
  let inputRef = useRef(null);
  let { thumbProps, inputProps, isDragging } = useSliderThumb(
    {
      index,
      trackRef,
      inputRef,
      name,
    },
    state,
  );

  let { focusProps, isFocusVisible } = useFocusRing();
  return (
    <div
      {...thumbProps}
      className={classNames("w-3 h-3 rounded-full shadow cursor-pointer", {
        "focus:ring-4 focus:outline-none focus:ring-brand-500/50":
          isFocusVisible,
        "bg-brand-700 dark:bg-brand-300": isDragging,
        "bg-brand-500": !isDragging,
      })}
    >
      <VisuallyHidden>
        <input ref={inputRef} {...mergeProps(inputProps, focusProps)} />
      </VisuallyHidden>
    </div>
  );
}

/**
 * PlayerSlider component represents the slider used in the audio player.
 *
 * @component
 * @param {AriaSliderProps} props - Component properties.
 */
function PlayerSlider(props: AriaSliderProps) {
  const trackRef = useRef<HTMLDivElement | null>(null);
  let numberFormatter = useNumberFormatter({ style: "decimal" });
  const state = useSliderState({ ...props, numberFormatter });
  const { groupProps, trackProps, labelProps, outputProps } = useSlider(
    props,
    state,
    trackRef,
  );
  return (
    <div {...groupProps} className="ml-2 w-36">
      {props.label && (
        <div className="flex justify-between text-xs text-ink-600 dark:text-ink-400">
          <VisuallyHidden>
            <label {...labelProps}>{props.label}</label>
          </VisuallyHidden>
          <output {...outputProps}>
            {secondsToTimeStr(state.getThumbValue(0))}
          </output>
          <output>{secondsToTimeStr(props.maxValue)}</output>
        </div>
      )}
      <div
        className="py-1 w-full cursor-pointer"
        {...trackProps}
        ref={trackRef}
      >
        <div className="w-full h-1 rounded-full bg-ink-900">
          <span
            className="relative h-1 bg-brand-600 rounded-full dark:bg-brand-200"
            style={{
              width: `${Math.min(state.getThumbPercent(0), 100)}%`,
            }}
          />
          <PlayerThumb
            index={0}
            state={state}
            trackRef={trackRef}
            name={"currentTime"}
          />
        </div>
      </div>
    </div>
  );
}
