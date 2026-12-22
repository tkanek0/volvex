import { useEffect, useState, type ReactNode } from "react";
import type { Connection } from "./api";
import { AudioRoute } from "./audio-route";
import { Check, Field, HintLabel, KeyCapture, NumberField, WordList } from "./settings-fields";
import type { AudioConfig, Behavior, Devices, Keys, ListenStatus, VoiceSettings, VoiceState } from "./types";

type Props = {
  audio: AudioConfig;
  behavior: Behavior;
  keys: Keys;
  voice: VoiceState | null;
  devices: Devices | null;
  listen: ListenStatus;
  connection: Connection;
  onChangeAudio: (values: Partial<AudioConfig>) => void;
  onChangeBehavior: (values: Partial<Behavior>) => void;
  onChangeKeys: (values: Partial<Keys>) => void;
  onChangeVoice: (values: Partial<VoiceSettings>) => void;
  onTestVoice: () => void;
  onClose: () => void;
  onRefreshDevices: () => void;
};

const SECTIONS = ["Audio", "Transcript", "Behavior", "Voice", "Shortcuts"] as const;
const THREAD_CHOICES = [1, 2, 4, 6, 8, 0];
type Section = (typeof SECTIONS)[number];

const SHORTCUTS: { key: keyof Keys; label: string; hint: string }[] = [
  { key: "send", label: "Send now", hint: "Enter Talk and send the latest utterances to the agent now." },
  { key: "stop", label: "Stop speaking", hint: "Stop the agent's voice." },
];

const SAVED_MS = 1500;

/**
 * Settings: sections on the left, the chosen section's settings on the right.
 * Every change is saved and applied at once; there is no Save button.
 */
export const SettingsDialog = ({
  audio,
  behavior,
  keys,
  voice,
  devices,
  listen,
  connection,
  onChangeAudio,
  onChangeBehavior,
  onChangeKeys,
  onChangeVoice,
  onTestVoice,
  onClose,
  onRefreshDevices,
}: Props) => {
  const [section, setSection] = useState<Section>("Audio");
  // Local copies show a change at once; the server's echo then confirms it.
  const [draft, setDraft] = useState<AudioConfig>(audio);
  const [voiceDraft, setVoiceDraft] = useState<VoiceSettings | null>(voice?.config ?? null);
  const [savedAt, setSavedAt] = useState(0);
  useEffect(() => setDraft(audio), [audio]);
  useEffect(() => setVoiceDraft(voice?.config ?? null), [voice?.config]);
  // Warnings about the route depend on the chosen devices.
  useEffect(onRefreshDevices, [onRefreshDevices, audio, voice?.config]);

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

  const audioSection = (
    <>
      <AudioRoute
        audio={draft}
        voice={voice}
        voiceDraft={voiceDraft}
        devices={devices}
        listen={listen}
        connection={connection}
        onAudio={set}
        onVoice={setVoice}
      />
      <div className="section-actions">
        <button onClick={onRefreshDevices}>Refresh devices</button>
      </div>
    </>
  );

  const transcriptSection = (
    <div className="row">
      <Field label="Language" hint="Language spoken, or auto-detect per utterance.">
        <select value={draft.language} onChange={(e) => set("language", e.target.value)}>
          {["ja", "en", "auto"].includes(draft.language) ? null : (
            <option value={draft.language}>{draft.language}</option>
          )}
          <option value="ja">Japanese (ja)</option>
          <option value="en">English (en)</option>
          <option value="auto">Auto-detect</option>
        </select>
      </Field>
      <Field label="Style" hint="Clean drops fillers such as “えー”; Verbatim keeps them.">
        <select value={draft.mode} onChange={(e) => set("mode", e.target.value as AudioConfig["mode"])}>
          <option value="clean">Clean</option>
          <option value="verbatim">Verbatim</option>
        </select>
      </Field>
      <Field
        label="Utterance gap (s)"
        hint="Silence that ends an utterance. Shorter is faster, but splits sentences more often."
      >
        <NumberField value={draft.min_silence} min={0.2} max={3} step={0.1} onCommit={(v) => set("min_silence", v)} />
      </Field>
    </div>
  );

  const behaviorSection = (
    <>
      <h3 className="settings-group">Sending trigger</h3>
      <Check
        label="Keyword"
        hint="Send when one of these words is heard. English words match whole words only (“AI” does not match “said”)."
        checked={behavior.keyword}
        onChange={(keyword) => setBehavior({ keyword })}
      />
      <WordList words={behavior.keywords} onChange={(keywords) => setBehavior({ keywords })} />
      <div className="row">
        <div className="field">
          <Check
            label="Periodic (s)"
            hint="Also send undelivered utterances at this interval, for context: the agent does not talk on them."
            checked={behavior.periodic}
            onChange={(periodic) => setBehavior({ periodic })}
          />
          <NumberField
            value={behavior.periodic_seconds}
            min={5}
            max={3600}
            step={5}
            onCommit={(v) => setBehavior({ periodic_seconds: v })}
          />
        </div>
        <span className="field" />
      </div>
      <h3 className="settings-group">Timing</h3>
      <div className="row">
        <Field
          label="Wait for pause (s)"
          hint="After a trigger, send once nobody has spoken for this long, so that one message carries a whole turn. Send now does not wait."
        >
          <NumberField
            value={behavior.pause_seconds}
            min={0.5}
            max={10}
            step={0.5}
            onCommit={(v) => setBehavior({ pause_seconds: v })}
          />
        </Field>
        <Field
          label="Back to Listen after (s)"
          hint="In Talk mode Auto, Talk ends this long after entering it or after the agent's voice stops."
        >
          <NumberField
            value={behavior.listen_after}
            min={5}
            max={300}
            step={5}
            onCommit={(v) => setBehavior({ listen_after: v })}
          />
        </Field>
      </div>
    </>
  );

  const voiceSection =
    voice === null || voiceDraft === null || voice.status === "missing" ? (
      <p className="hint">
        Not set up. Run <code>uv run volvex voice-setup</code> once in a terminal (it asks you to accept the
        VOICEVOX terms), then restart Volvex.
      </p>
    ) : voice.status !== "ready" ? (
      <p className="hint">{voice.status === "loading" ? "Loading voices…" : `Failed to load: ${voice.error}`}</p>
    ) : (
      <>
        <div className="row">
          <Field label="Voice" hint={`VOICEVOX voice. Credit: ${voice.credit || "VOICEVOX"}.`}>
            <select value={voiceDraft.style_id} onChange={(e) => setVoice("style_id", Number(e.target.value))}>
              {voice.styles.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Speed" hint="Speaking rate; 1.0 is normal.">
            <NumberField value={voiceDraft.speed} min={0.5} max={2} step={0.1} onCommit={(v) => setVoice("speed", v)} />
          </Field>
        </div>
        <div className="row">
          <Field
            label="Synthesis threads"
            hint="CPU threads for the voice. Fewer leave the CPU to the audio, which can crackle while the next sentence is synthesized; too few make speech start late."
          >
            <select value={voiceDraft.threads} onChange={(e) => setVoice("threads", Number(e.target.value))}>
              {THREAD_CHOICES.map((n) => (
                <option key={n} value={n}>
                  {n === 0 ? "All" : n}
                </option>
              ))}
            </select>
          </Field>
          <Field
            label="Monitor delay (ms)"
            hint="Plays the agent's voice to you this much later than to the meeting, so that the meeting app's echo cancellation does not take it for an echo of your speaker."
          >
            <NumberField
              value={voiceDraft.monitor_delay}
              min={0}
              max={1000}
              step={50}
              onCommit={(v) => setVoice("monitor_delay", v)}
            />
          </Field>
        </div>
        <div className="section-actions">
          <button onClick={onTestVoice} title="Plays on your own speaker only">
            Test voice
          </button>
        </div>
      </>
    );

  const shortcutsSection = (
    <div className="shortcut-rows">
      {SHORTCUTS.map(({ key, label, hint }) => (
        <div key={key} className="shortcut-row">
          <HintLabel text={label} hint={hint} />
          <KeyCapture value={keys[key]} onCommit={(v) => setKey({ [key]: v })} />
        </div>
      ))}
    </div>
  );

  const content: Record<Section, ReactNode> = {
    Audio: audioSection,
    Transcript: transcriptSection,
    Behavior: behaviorSection,
    Voice: voiceSection,
    Shortcuts: shortcutsSection,
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal settings" onClick={(e) => e.stopPropagation()}>
        <h2>
          Settings {savedAt !== 0 && <span className="saved">Saved</span>}
        </h2>
        <div className="settings-body">
          <nav className="settings-nav">
            {SECTIONS.map((name) => (
              <button key={name} className={name === section ? "on" : ""} onClick={() => setSection(name)}>
                {name}
              </button>
            ))}
          </nav>
          <div className="settings-pane">{content[section]}</div>
        </div>
        <div className="modal-actions">
          <span className="spacer" />
          <button className="primary" onClick={onClose}>
            Close
          </button>
        </div>
      </div>
    </div>
  );
};
