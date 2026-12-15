import { useEffect, useState, type ReactNode } from "react";
import { Check, DeviceSelect, Field, HintLabel, KeyCapture, NumberField, WordList } from "./settings-fields";
import type { AudioConfig, Behavior, Devices, Keys, TalkMode, VoiceSettings, VoiceState } from "./types";

type Props = {
  audio: AudioConfig;
  behavior: Behavior;
  keys: Keys;
  voice: VoiceState | null;
  devices: Devices | null;
  onChangeAudio: (values: Partial<AudioConfig>) => void;
  onChangeBehavior: (values: Partial<Behavior>) => void;
  onChangeKeys: (values: Partial<Keys>) => void;
  onChangeVoice: (values: Partial<VoiceSettings>) => void;
  onTestVoice: () => void;
  onClose: () => void;
  onRefreshDevices: () => void;
};

const SECTIONS = ["Audio", "Trigger", "Talk", "Shortcuts"] as const;
type Section = (typeof SECTIONS)[number];

const SHORTCUTS: { key: keyof Keys; label: string; hint: string }[] = [
  { key: "send", label: "Send now", hint: "Enter Talk and send the latest utterances to the agent now." },
  { key: "stop", label: "Stop speaking", hint: "Stop the agent's voice." },
];

const TALK_MODES: { mode: TalkMode; label: string }[] = [
  { mode: "off", label: "Off" },
  { mode: "auto", label: "Auto" },
  { mode: "always", label: "Always" },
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

  const audioSection = (
    <>
      <Field label="Meeting audio" hint="Speaker whose output is captured as the other participants (“others”).">
        <DeviceSelect value={draft.speaker} options={devices?.speakers ?? []} onChange={(v) => set("speaker", v)} />
      </Field>
      <Field label="Microphone" hint="Your microphone, transcribed as “me”.">
        <DeviceSelect value={draft.mic} options={devices?.microphones ?? []} onChange={(v) => set("mic", v)} />
      </Field>
      {voiceDraft !== null && (
        <Check
          label="Send to meeting"
          hint="Mix your microphone into the virtual microphone that the meeting app uses. Off mutes you in the meeting; transcription goes on."
          checked={voiceDraft.mic_to_meeting}
          onChange={(on) => setVoice("mic_to_meeting", on)}
        />
      )}
      {voice !== null && !voice.route.open && (
        <p className="warning">{voice.route.error || "The audio route is not open."}</p>
      )}
      <div className="row">
        <Field label="Language" hint="Language of the meeting, or auto-detect per utterance.">
          <select value={draft.language} onChange={(e) => set("language", e.target.value)}>
            {["ja", "en", "auto"].includes(draft.language) ? null : (
              <option value={draft.language}>{draft.language}</option>
            )}
            <option value="ja">Japanese (ja)</option>
            <option value="en">English (en)</option>
            <option value="auto">Auto-detect</option>
          </select>
        </Field>
        <Field label="Transcript" hint="Clean drops fillers such as “えー”; Verbatim keeps them.">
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
      <div className="section-actions">
        <button onClick={onRefreshDevices}>Refresh devices</button>
      </div>
    </>
  );

  const triggerSection = (
    <>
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
      </div>
    </>
  );

  const talkModeSection = (
    <div className="row">
      <div className="field">
        <HintLabel
          text="Mode"
          hint="When the agent may talk in the meeting. Off: never; it replies in its terminal. Auto: after a keyword or Send now, then back to Listen. Always: every utterance may get a spoken answer (one-to-one use)."
        />
        <span className="segmented">
          {TALK_MODES.map(({ mode, label }) => (
            <button
              key={mode}
              className={behavior.talk === mode ? "on" : ""}
              onClick={() => setBehavior({ talk: mode })}
            >
              {label}
            </button>
          ))}
        </span>
      </div>
      <Field
        label="Back to Listen after (s)"
        hint="In Auto, Talk ends this long after entering it or after the agent last spoke."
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
        <Field label="Virtual mic" hint="Where the meeting hears the agent. Set the meeting app's microphone to its other end.">
          <DeviceSelect
            value={voiceDraft.output}
            options={devices?.speakers ?? []}
            onChange={(v) => setVoice("output", v)}
            empty="(auto: CABLE Input / BlackHole)"
          />
        </Field>
        <div className="field">
          <Check
            label="Monitor"
            hint="Also play the agent's voice on your own speaker or headphones."
            checked={voiceDraft.monitor}
            onChange={(on) => setVoice("monitor", on)}
          />
          <DeviceSelect
            value={voiceDraft.monitor_device}
            options={devices?.speakers ?? []}
            onChange={(v) => setVoice("monitor_device", v)}
          />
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
    Trigger: triggerSection,
    Talk: (
      <>
        {talkModeSection}
        {voiceSection}
      </>
    ),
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
