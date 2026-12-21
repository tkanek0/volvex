import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import type { Connection } from "./api";
import { IS_WINDOWS } from "./platform";
import { DeviceSelect, HintLabel } from "./settings-fields";
import type { AudioConfig, Devices, Levels, ListenStatus, VoiceSettings, VoiceState } from "./types";

type Props = {
  audio: AudioConfig;
  voice: VoiceState | null;
  voiceDraft: VoiceSettings | null;
  devices: Devices | null;
  listen: ListenStatus;
  connection: Connection;
  onAudio: <K extends keyof AudioConfig>(key: K, value: AudioConfig[K]) => void;
  onVoice: <K extends keyof VoiceSettings>(key: K, value: VoiceSettings[K]) => void;
};

const LEVELS_MS = 100;
/** Glitches warn only while they keep happening: those within this window. */
const GLITCH_WINDOW_MS = 10_000;
/** Size of the drawing; it is scaled down to fit a narrower pane. */
const W = 580;
const H = 370;
const NO_LEVELS: Levels = { mic: null, output: null, monitor: null, others: null, underruns: 0, drops: 0 };

type Wire = "on" | "off" | "error";

/**
 * A knife switch drawn on a wire: closed (in line with the wire) when on, its lever raised when off.
 * The lever turns about its left contact.
 */
const Switch = ({ x, y, hint, on, onChange }: { x: number; y: number; hint: string; on: boolean; onChange: (on: boolean) => void }) => (
  <g
    className={`route-switch ${on ? "on" : ""}`}
    role="switch"
    aria-checked={on}
    tabIndex={0}
    onClick={() => onChange(!on)}
    onKeyDown={(e) => {
      if (e.key === " " || e.key === "Enter") {
        e.preventDefault();
        onChange(!on);
      }
    }}
  >
    <title>{hint}</title>
    <rect x={x - 8} y={y - 34} width={48} height={44} className="switch-hit" />
    <line
      x1={x}
      y1={y}
      x2={x + 32}
      y2={y}
      className="switch-lever"
      style={{ transform: `rotate(${on ? 0 : -65}deg)`, transformOrigin: `${x}px ${y}px` }}
    />
    <circle cx={x} cy={y} r={3.5} className="switch-contact" />
    <circle cx={x + 32} cy={y} r={3.5} className="switch-contact" />
  </g>
);

/** Peak level as a bar over -60..0 dBFS; empty while the stream is closed. */
const Meter = ({ level }: { level: number | null }) => (
  <span className="meter">
    <span style={{ width: `${level === null ? 0 : Math.max(0, Math.min(1, (20 * Math.log10(level + 1e-9) + 60) / 60)) * 100}%` }} />
  </span>
);

/** A box of the route: its name, then its level (if it has one), then its contents. */
const Node = ({
  x,
  y,
  title,
  hint,
  level,
  children,
}: {
  x: number;
  y: number;
  title: string;
  hint: string;
  level?: number | null;
  children?: ReactNode;
}) => (
  <div className="route-node" style={{ left: x, top: y }}>
    <HintLabel text={title} hint={hint} />
    {level !== undefined && <Meter level={level} />}
    {children}
  </div>
);

/** Scale of the drawing that fits the width of its container (never enlarged). */
const useFitScale = (): [RefObject<HTMLDivElement | null>, number] => {
  const ref = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(1);
  useEffect(() => {
    const element = ref.current;
    if (element === null) return undefined;
    const observer = new ResizeObserver(() => setScale(Math.min(1, element.clientWidth / W)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, scale];
};

/**
 * Settings → Audio: the audio route drawn as a graph whose nodes choose the devices,
 * with live level meters and the problems found in it.
 */
export const AudioRoute = ({ audio, voice, voiceDraft, devices, listen, connection, onAudio, onVoice }: Props) => {
  const [levels, setLevels] = useState<Levels>(NO_LEVELS);
  const [glitches, setGlitches] = useState(0);
  const [fitRef, scale] = useFitScale();
  useEffect(() => {
    // Running totals since the route opened, sampled over the last GLITCH_WINDOW_MS.
    let samples: { at: number; total: number }[] = [];
    const off = connection.onEvent((event) => {
      if (event.type !== "levels") return;
      setLevels(event);
      const now = Date.now();
      const total = event.underruns + event.drops;
      if (samples.length > 0 && total < samples[samples.length - 1].total) samples = []; // reopened
      samples = [...samples.filter((s) => now - s.at <= GLITCH_WINDOW_MS), { at: now, total }];
      setGlitches(total - samples[0].total);
    });
    const timer = window.setInterval(() => connection.send({ type: "get_levels" }), LEVELS_MS);
    return () => {
      off();
      window.clearInterval(timer);
    };
  }, [connection]);

  const route = voice?.route ?? { open: false, error: "", devices: {} };
  const speaker = audio.speaker || devices?.defaults.speakers || "default speaker";
  const listening = listen === "on" ? "on" : "off";
  const routed = (on: boolean): Wire => (!route.open ? "error" : on ? "on" : "off");
  const toYou = routed(route.devices.monitor !== undefined);
  const wires: [string, Wire][] = [
    ["M160,62 H215", listening],
    ["M160,145 C190,145 185,72 215,72", listening],
    ["M160,170 H385", routed(route.devices.mic !== undefined)],
    ["M375,256 C392,256 397,215 397,182", routed(voice?.status === "ready")],
    ["M409,170 H420", route.open ? "on" : "error"],
    ["M295,292 V330 H340", toYou],
    ["M372,330 H420", toYou],
  ];
  const warnings = [
    ...(route.open ? [] : [route.error || "The audio route is not open."]),
    ...(devices?.warnings ?? []),
    ...(glitches > 0 ? [`Your voice to others glitched ${glitches} times in the last 10 s (gaps or skips).`] : []),
  ];

  return (
    <>
      <div className="route-fit" ref={fitRef} style={{ height: H * scale }}>
        <div className="route" style={{ width: W, height: H, transform: `scale(${scale})` }}>
          <svg className="route-wires" width={W} height={H}>
            {wires.map(([d, state]) => (
              <path key={d} d={d} className={`wire ${state}`} />
            ))}
            <circle cx="397" cy="170" r="12" className={`mixer ${route.open ? "on" : "error"}`} />
            <text x="397" y="175" textAnchor="middle" className="mixer-label">
              +
            </text>
            {voiceDraft !== null && (
              <Switch
                x={340}
                y={330}
                hint="Also play the agent's voice to you, on the speaker of Others' voice. While it plays, Others' voice is not transcribed."
                on={voiceDraft.monitor}
                onChange={(on) => onVoice("monitor", on)}
              />
            )}
          </svg>
          <span className="route-column" style={{ left: 0 }}>
            IN · Volvex hears
          </span>
          <span className="route-column" style={{ left: 215 }}>
            Volvex
          </span>
          <span className="route-column" style={{ left: 420 }}>
            OUT · Volvex plays
          </span>
          <Node
            x={0}
            y={28}
            title="Others' voice"
            hint="The other participants, taken from the speaker the meeting plays on (your headphones)."
            level={levels.others}
          >
            <DeviceSelect
              value={audio.speaker}
              options={devices?.speakers ?? []}
              empty={`Default (${devices?.defaults.speakers || "?"})`}
              onChange={(v) => onAudio("speaker", v)}
            />
          </Node>
          <Node x={0} y={130} title="Your voice" hint="Your microphone: transcribed, and sent to the meeting." level={levels.mic}>
            <DeviceSelect
              value={audio.mic}
              options={devices?.microphones ?? []}
              empty={`Default (${devices?.defaults.microphones || "?"})`}
              onChange={(v) => onAudio("mic", v)}
            />
          </Node>
          <Node x={215} y={28} title="Transcript" hint="Others' voice and your voice are transcribed while listening.">
            <span className="route-note">{listen === "on" ? "listening" : listen === "off" ? "paused" : listen}</span>
          </Node>
          <Node x={215} y={236} title="Agent voice" hint="What the agent says with its speak tool (VOICEVOX). Choose the voice in Settings → Voice.">
            <span className="route-note">
              {voice === null || voice.status === "missing"
                ? "not set up"
                : voice.status === "ready"
                  ? voice.speaking
                    ? "speaking"
                    : "ready"
                  : voice.status}
            </span>
          </Node>
          {voiceDraft !== null && (
            <Node
              x={420}
              y={130}
              title="To others"
              hint="The virtual cable: Volvex plays your voice and the agent's voice into it while it runs. Choose its other end as the meeting app's microphone."
              level={levels.output}
            >
              <DeviceSelect
                value={voiceDraft.output}
                options={devices?.virtual ?? []}
                empty={`Auto (${route.devices.output ?? "not found"})`}
                onChange={(v) => onVoice("output", v)}
              />
            </Node>
          )}
          <Node x={420} y={292} title="To you" hint="The agent's voice on your own speaker: the one of Others' voice." level={levels.monitor}>
            <span className="route-note route-device" title={speaker}>
              {voiceDraft?.monitor ? speaker : "off"}
            </span>
          </Node>
        </div>
      </div>
      {warnings.map((text) => (
        <p key={text} className="warning">
          {text}
        </p>
      ))}
      {IS_WINDOWS && (
        <p className="hint">
          Turn off Windows “Listen to this device” for your microphone, or the meeting hears you
          twice.
        </p>
      )}
    </>
  );
};
