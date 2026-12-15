/** Who said something: the user, other participants, or the agent. */
export type Speaker = "me" | "others" | "ai";

export type Utterance = {
  seq: number;
  speaker: Speaker;
  text: string;
  started_at: number;
  ended_at: number;
  transcribed_at: number;
  asr_seconds: number;
};

export type AgentKind = "claude" | "codex";

export type AgentPreset = {
  name: string;
  kind: AgentKind;
  command: string[];
};

export type MeetingState = "live" | "ending" | "ended";
export type MinutesState = "none" | "writing" | "done" | "skipped" | "failed";
export type RequestKind = "addressed" | "talk" | "periodic" | "minutes";

export type MeetingInfo = {
  id: string;
  title: string;
  dir: string;
  agent: string;
  kind: AgentKind;
  command: string[];
  state: MeetingState;
  agentState: "running" | "exited";
  /** Whether the agent is in Talk (may respond to every utterance). */
  talking: boolean;
  /** Whether updates reach the agent through its channel (instead of its terminal). */
  channel: boolean;
  pending: RequestKind[];
  minutes: MinutesState;
  startedAt: number;
  endedAt: number | null;
};

export type Recording = { defaultRoot: string; recent: string[] };

export type AudioConfig = {
  speaker: string;
  mic: string;
  language: string;
  mode: "clean" | "verbatim";
  min_silence: number;
};

export type TalkMode = "off" | "auto" | "always";

export type Behavior = {
  talk: TalkMode;
  listen_after: number;
  keyword: boolean;
  keywords: string[];
  periodic: boolean;
  periodic_seconds: number;
  pause_seconds: number;
};

export type Keys = { send: string; stop: string };

export type VoiceSettings = {
  style_id: number;
  speed: number;
  output: string;
  monitor: boolean;
};

export type VoiceState = {
  status: "missing" | "loading" | "ready" | "error";
  error: string;
  speaking: boolean;
  queued: number;
  styles: { id: number; label: string }[];
  config: VoiceSettings;
  credit: string;
  home: string;
  /** The audio route to the virtual microphone, and the devices it opened. */
  route: { open: boolean; error: string; devices: { output?: string; mic?: string; monitor?: string } };
};

export type ListenStatus = "off" | "loading" | "on" | "stopping";

export type Devices = {
  speakers: string[];
  microphones: string[];
  /** Speakers that are virtual cables: the choices for the meeting's microphone. */
  virtual: string[];
  defaults: { speakers: string; microphones: string };
  /** Problems in the chosen route, e.g. the virtual microphone's other end chosen as the microphone. */
  warnings: string[];
};

/** Peak levels (0-1) since the last request; null where the stream is not open. */
export type Levels = {
  mic: number | null;
  output: number | null;
  monitor: number | null;
  meeting: number | null;
  underruns: number;
  drops: number;
};

export type NoticeLevel = "info" | "error";

/** Messages pushed by the Python server. */
export type ServerEvent =
  | {
      type: "snapshot";
      audio: AudioConfig;
      behavior: Behavior;
      keys: Keys;
      agents: AgentPreset[];
      recording: Recording;
      configPath: string;
      meetings: MeetingInfo[];
      currentId: string | null;
      listen: ListenStatus;
      voice: VoiceState;
      transcripts: Record<string, Utterance[]>;
    }
  | { type: "utterance"; id: string; utterance: Utterance }
  | { type: "meeting"; meeting: MeetingInfo }
  | { type: "meeting_removed"; id: string }
  | { type: "current"; id: string | null }
  | { type: "recording"; recording: Recording }
  | { type: "listen"; status: ListenStatus }
  | { type: "audio"; audio: AudioConfig }
  | { type: "behavior"; behavior: Behavior }
  | { type: "keys"; keys: Keys }
  | ({ type: "voice" } & VoiceState)
  | { type: "voice_activity"; speaking: boolean; queued: number }
  | ({ type: "devices" } & Devices)
  | ({ type: "levels" } & Levels)
  | { type: "term"; id: string; data: string }
  | { type: "term_replay"; id: string; data: string }
  | { type: "notice"; level: NoticeLevel; text: string };

export type NewMeeting = { title: string; root: string; agent: string };

/** Requests sent to the Python server. */
export type ClientRequest =
  | ({ type: "start_meeting"; cols: number; rows: number } & NewMeeting)
  | { type: "end_meeting"; minutes: boolean }
  | { type: "finish_now"; id: string }
  | { type: "remove_meeting"; id: string }
  | { type: "set_behavior"; behavior: Partial<Behavior> }
  | { type: "set_keys"; keys: Partial<Keys> }
  | { type: "send" }
  | { type: "term_input"; id: string; data: string }
  | { type: "term_resize"; id: string; cols: number; rows: number }
  | { type: "listen"; on: boolean }
  | { type: "set_audio"; audio: Partial<AudioConfig> }
  | { type: "get_devices" }
  | { type: "get_levels" }
  | { type: "set_voice"; voice: Partial<VoiceSettings> }
  | { type: "test_voice" }
  | { type: "stop_speech" };
