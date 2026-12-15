import { useEffect, useState } from "react";
import { comboOf, display } from "./keys";
import type { AudioConfig, Behavior, Devices, Keys, VoiceSettings, VoiceState } from "./types";

type Props = {
  audio: AudioConfig;
  behavior: Behavior;
  keys: Keys;
  voice: VoiceState | null;
  devices: Devices | null;
  configPath: string;
  onChangeAudio: (values: Partial<AudioConfig>) => void;
  onChangeBehavior: (values: Partial<Behavior>) => void;
  onChangeKeys: (values: Partial<Keys>) => void;
  onChangeVoice: (values: Partial<VoiceSettings>) => void;
  onTestVoice: () => void;
  onClose: () => void;
  onRefreshDevices: () => void;
};

const SAVED_MS = 1500;

const DeviceSelect = ({
  value,
  options,
  onChange,
  empty = "(system default)",
}: {
  value: string;
  options: string[];
  onChange: (value: string) => void;
  empty?: string;
}) => {
  // Keep a configured substring visible even if no device name equals it.
  const all = value !== "" && !options.includes(value) ? [value, ...options] : options;
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{empty}</option>
      {all.map((name) => (
        <option key={name} value={name}>
          {name}
        </option>
      ))}
    </select>
  );
};

/** A number input that commits on blur or Enter, so half-typed values are never saved. */
const NumberField = ({
  value,
  min,
  max,
  step,
  onCommit,
}: {
  value: number;
  min: number;
  max: number;
  step: number;
  onCommit: (value: number) => void;
}) => {
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  const commit = (): void => {
    const parsed = Number(text);
    if (text.trim() === "" || !Number.isFinite(parsed)) {
      setText(String(value));
      return;
    }
    const clamped = Math.min(max, Math.max(min, parsed));
    setText(String(clamped));
    if (clamped !== value) onCommit(clamped);
  };
  return (
    <input
      type="number"
      min={min}
      max={max}
      step={step}
      value={text}
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === "Enter") commit();
      }}
    />
  );
};

/** A field that records the next key combination pressed in it (Escape cancels). */
const KeyCapture = ({ value, onCommit }: { value: string; onCommit: (spec: string) => void }) => {
  const [waiting, setWaiting] = useState(false);
  return (
    <button
      className="key-capture"
      onClick={() => setWaiting(true)}
      onBlur={() => setWaiting(false)}
      onKeyDown={(e) => {
        if (!waiting) return;
        e.preventDefault();
        e.stopPropagation(); // keep Escape from closing the dialog
        if (e.key === "Escape") {
          setWaiting(false);
          return;
        }
        const combo = comboOf(e.nativeEvent);
        if (combo === null) return;
        setWaiting(false);
        if (combo !== value) onCommit(combo);
      }}
    >
      {waiting ? "Press keys…" : value ? display(value) : "(none)"}
    </button>
  );
};

/**
 * Dialog for the global audio settings: capture devices, transcription and the agent's voice.
 * Every change is saved and applied at once; there is no Save button.
 */
export const AudioSettings = ({
  audio,
  behavior,
  keys,
  voice,
  devices,
  configPath,
  onChangeAudio,
  onChangeBehavior,
  onChangeKeys,
  onChangeVoice,
  onTestVoice,
  onClose,
  onRefreshDevices,
}: Props) => {
  // Local copies show a change at once; the server's echo then confirms it.
  const [draft, setDraft] = useState<AudioConfig>(audio);
  const [voiceDraft, setVoiceDraft] = useState<VoiceSettings | null>(voice?.config ?? null);
  const [savedAt, setSavedAt] = useState(0);
  useEffect(() => setDraft(audio), [audio]);
  useEffect(() => setVoiceDraft(voice?.config ?? null), [voice?.config]);
  useEffect(onRefreshDevices, [onRefreshDevices]);

  useEffect(() => {
    if (savedAt === 0) return undefined;
    const timer = window.setTimeout(() => setSavedAt(0), SAVED_MS);
    return () => window.clearTimeout(timer);
  }, [savedAt]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent): void => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const set = <K extends keyof AudioConfig>(key: K, value: AudioConfig[K]): void => {
    setDraft((d) => ({ ...d, [key]: value }));
    onChangeAudio({ [key]: value });
    setSavedAt(Date.now());
  };
  const setBehavior = (values: Partial<Behavior>): void => {
    onChangeBehavior(values);
    setSavedAt(Date.now());
  };
  const setKey = (values: Partial<Keys>): void => {
    onChangeKeys(values);
    setSavedAt(Date.now());
  };
  const setVoice = <K extends keyof VoiceSettings>(key: K, value: VoiceSettings[K]): void => {
    setVoiceDraft((d) => (d === null ? d : { ...d, [key]: value }));
    onChangeVoice({ [key]: value });
    setSavedAt(Date.now());
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2>
          Settings {savedAt !== 0 && <span className="saved">Saved</span>}
        </h2>
        <p className="hint">Changes apply immediately, also while listening.</p>
        <label>
          Meeting audio (speaker to capture)
          <DeviceSelect value={draft.speaker} options={devices?.speakers ?? []} onChange={(v) => set("speaker", v)} />
        </label>
        <label>
          Your microphone
          <DeviceSelect value={draft.mic} options={devices?.microphones ?? []} onChange={(v) => set("mic", v)} />
        </label>
        <div className="row">
          <label>
            Language
            <select value={draft.language} onChange={(e) => set("language", e.target.value)}>
              {["ja", "en", "auto"].includes(draft.language) ? null : (
                <option value={draft.language}>{draft.language}</option>
              )}
              <option value="ja">Japanese (ja)</option>
              <option value="en">English (en)</option>
              <option value="auto">Auto-detect</option>
            </select>
          </label>
          <label>
            Transcript
            <select value={draft.mode} onChange={(e) => set("mode", e.target.value as AudioConfig["mode"])}>
              <option value="clean">Clean (no fillers)</option>
              <option value="verbatim">Verbatim</option>
            </select>
          </label>
          <label>
            Pause that ends an utterance (s)
            <NumberField
              value={draft.min_silence}
              min={0.2}
              max={3}
              step={0.1}
              onCommit={(v) => set("min_silence", v)}
            />
          </label>
        </div>
        <h3>Sending to the agent</h3>
        <div className="row">
          <label className="checkbox">
            <input
              type="checkbox"
              checked={behavior.keyword}
              onChange={(e) => setBehavior({ keyword: e.target.checked })}
            />
            When its name is heard
          </label>
          <label className="checkbox">
            <input
              type="checkbox"
              checked={behavior.periodic}
              onChange={(e) => setBehavior({ periodic: e.target.checked })}
            />
            Every (s)
          </label>
          <label>
            &nbsp;
            <NumberField
              value={behavior.periodic_seconds}
              min={5}
              max={3600}
              step={5}
              onCommit={(v) => setBehavior({ periodic_seconds: v })}
            />
          </label>
          <label>
            Talk lasts after the agent spoke (s)
            <NumberField
              value={behavior.talk_window}
              min={5}
              max={300}
              step={5}
              onCommit={(v) => setBehavior({ talk_window: v })}
            />
          </label>
        </div>
        <p className="hint">
          In Talk every utterance is sent at once. Periodic sends are for context: the agent does
          not talk on them.
        </p>
        <h3>Shortcuts</h3>
        <div className="row">
          <label>
            Talk now
            <KeyCapture value={keys.talk} onCommit={(v) => setKey({ talk: v })} />
          </label>
          <label>
            Stop speaking
            <KeyCapture value={keys.stop} onCommit={(v) => setKey({ stop: v })} />
          </label>
        </div>
        <h3>Agent voice (VOICEVOX)</h3>
        {voice === null || voiceDraft === null || voice.status === "missing" ? (
          <p className="hint">
            Not set up. Run <code>uv run volvex voice-setup</code> once in a terminal (it asks you to
            accept the VOICEVOX terms), then restart Volvex.
          </p>
        ) : voice.status !== "ready" ? (
          <p className="hint">{voice.status === "loading" ? "Loading voices…" : `Failed to load: ${voice.error}`}</p>
        ) : (
          <>
            <div className="row">
              <label>
                Voice
                <select
                  value={voiceDraft.style_id}
                  onChange={(e) => setVoice("style_id", Number(e.target.value))}
                >
                  {voice.styles.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Speed
                <NumberField
                  value={voiceDraft.speed}
                  min={0.5}
                  max={2}
                  step={0.1}
                  onCommit={(v) => setVoice("speed", v)}
                />
              </label>
            </div>
            <label>
              Virtual microphone (the meeting app's microphone is its other end)
              <DeviceSelect
                value={voiceDraft.output}
                options={devices?.speakers ?? []}
                onChange={(v) => setVoice("output", v)}
                empty="(auto: CABLE Input / BlackHole)"
              />
            </label>
            <div className="row">
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={voiceDraft.monitor}
                  onChange={(e) => setVoice("monitor", e.target.checked)}
                />
                Also play on
              </label>
              <label>
                &nbsp;
                <DeviceSelect
                  value={voiceDraft.monitor_device}
                  options={devices?.speakers ?? []}
                  onChange={(v) => setVoice("monitor_device", v)}
                />
              </label>
            </div>
            <p className="hint">
              Voice: {voice.credit || "VOICEVOX"}. The test plays on your own speaker only.
            </p>
          </>
        )}
        <p className="hint">
          Saved to <code>{configPath}</code> (agents are defined there too).
        </p>
        <div className="modal-actions">
          <button onClick={onRefreshDevices}>Refresh devices</button>
          <button disabled={voice?.status !== "ready"} onClick={onTestVoice}>
            Test voice
          </button>
          <span className="spacer" />
          <button className="primary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
};
