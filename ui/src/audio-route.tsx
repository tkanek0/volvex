import { useEffect, useState, type ReactNode } from "react";
import type { Connection } from "./api";
import { Check, DeviceSelect, HintLabel } from "./settings-fields";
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
const NO_LEVELS: Levels = { mic: null, output: null, monitor: null, meeting: null, underruns: 0, drops: 0 };

type Wire = "on" | "off" | "error";

/** Peak level as a bar over -60..0 dBFS; nothing while the stream is closed. */
const Meter = ({ level }: { level: number | null }) =>
  level === null ? null : (
    <span className="meter">
      <span style={{ width: `${Math.max(0, Math.min(1, (20 * Math.log10(level + 1e-9) + 60) / 60)) * 100}%` }} />
    </span>
  );

const Node = ({
  x,
  y,
  title,
  hint,
  level = null,
  children,
}: {
  x: number;
  y: number;
  title: ReactNode;
  hint?: string;
  level?: number | null;
  children?: ReactNode;
}) => (
  <div className="route-node" style={{ left: x, top: y }}>
    <div className="route-node-head">
      {typeof title === "string" && hint !== undefined ? <HintLabel text={title} hint={hint} /> : title}
      <Meter level={level} />
    </div>
    {children}
  </div>
);

/**
 * Settings → Audio: the audio route drawn as a graph whose nodes choose the devices,
 * with live level meters and the problems found in it.
 */
export const AudioRoute = ({ audio, voice, voiceDraft, devices, listen, connection, onAudio, onVoice }: Props) => {
  const [levels, setLevels] = useState<Levels>(NO_LEVELS);
  useEffect(() => {
    const off = connection.onEvent((event) => {
      if (event.type === "levels") setLevels(event);
    });
    const timer = window.setInterval(() => connection.send({ type: "get_levels" }), LEVELS_MS);
    return () => {
      off();
      window.clearInterval(timer);
    };
  }, [connection]);

  const route = voice?.route ?? { open: false, error: "", devices: {} };
  const speakers = devices?.speakers ?? [];
  const defaultSpeaker = `Default (${devices?.defaults.speakers || "?"})`;
  const listening = listen === "on" ? "on" : "off";
  const muted = voiceDraft !== null && !voiceDraft.mic_to_meeting;
  const wires: [string, Wire][] = [
    ["M200,31 H390", listening],
    ["M200,118 C300,118 300,45 390,45", listening],
    ["M200,138 C245,138 245,171 288,171", !route.open ? "error" : muted || !route.devices.mic ? "off" : "on"],
    ["M200,236 C245,236 245,171 288,171", !route.open ? "error" : voice?.status === "ready" ? "on" : "off"],
    ["M312,171 H390", route.open ? "on" : "error"],
    ["M200,246 C300,246 300,281 390,281", route.devices.monitor ? "on" : "off"],
  ];
  const glitches = levels.underruns + levels.drops;
  const warnings = [
    ...(route.open ? [] : [route.error || "The audio route is not open."]),
    ...(devices?.warnings ?? []),
    ...(glitches > 0
      ? [`Your microphone glitched in the meeting: ${levels.underruns} gaps, ${levels.drops} skips since the route opened.`]
      : []),
  ];

  return (
    <>
      <div className="route">
        <svg className="route-wires" width="590" height="316">
          {wires.map(([d, state]) => (
            <path key={d} d={d} className={`wire ${state}`} />
          ))}
          <circle cx="300" cy="171" r="12" className={`mixer ${route.open ? "on" : "error"}`} />
          <text x="300" y="176" textAnchor="middle" className="mixer-label">
            +
          </text>
        </svg>
        <Node x={0} y={0} title="Meeting audio" hint="The speaker the meeting plays on; Volvex records it as “others”." level={levels.meeting}>
          <DeviceSelect value={audio.speaker} options={speakers} empty={defaultSpeaker} onChange={(v) => onAudio("speaker", v)} />
        </Node>
        <Node x={0} y={96} title="Microphone" hint="Your microphone: transcribed as “me” and sent to the meeting." level={levels.mic}>
          <DeviceSelect
            value={audio.mic}
            options={devices?.microphones ?? []}
            empty={`Default (${devices?.defaults.microphones || "?"})`}
            onChange={(v) => onAudio("mic", v)}
          />
        </Node>
        {voiceDraft !== null && (
          <div className="route-chip" style={{ left: 210, top: 146 }}>
            <Check
              label="Send"
              hint="Send your microphone to the meeting. Off mutes you in the meeting; transcription goes on."
              checked={voiceDraft.mic_to_meeting}
              onChange={(on) => onVoice("mic_to_meeting", on)}
            />
          </div>
        )}
        <Node
          x={0}
          y={214}
          title="Agent voice"
          hint="What the agent says with its speak tool (VOICEVOX). Set the voice in Talk."
        >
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
        <Node x={390} y={0} title="Transcript" hint="Both inputs are transcribed while listening.">
          <span className="route-note">{listen === "on" ? "listening" : listen === "off" ? "paused" : listen}</span>
        </Node>
        {voiceDraft !== null && (
          <>
            <Node
              x={390}
              y={140}
              title="Virtual mic"
              hint="Volvex plays your microphone and the agent's voice here while it runs. The meeting app's microphone must be its other end (e.g. CABLE Output)."
              level={levels.output}
            >
              <DeviceSelect
                value={voiceDraft.output}
                options={speakers}
                empty={`Auto (${route.devices.output ?? "not found"})`}
                onChange={(v) => onVoice("output", v)}
              />
            </Node>
            <span className="route-note route-app" style={{ left: 390, top: 206 }}>
              → meeting app mic: CABLE Output
            </span>
            <Node
              x={390}
              y={250}
              title={
                <Check
                  label="Monitor"
                  hint="Also play the agent's voice on your own speaker or headphones."
                  checked={voiceDraft.monitor}
                  onChange={(on) => onVoice("monitor", on)}
                />
              }
              level={levels.monitor}
            >
              <DeviceSelect
                value={voiceDraft.monitor_device}
                options={speakers}
                empty={defaultSpeaker}
                onChange={(v) => onVoice("monitor_device", v)}
              />
            </Node>
          </>
        )}
      </div>
      {warnings.map((text) => (
        <p key={text} className="warning">
          {text}
        </p>
      ))}
      <p className="hint">
        Turn off Windows “Listen to this device” for your microphone, or the meeting hears you twice.
      </p>
    </>
  );
};
