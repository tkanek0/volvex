import type {
  AgentPreset,
  AudioConfig,
  Behavior,
  Devices,
  Keys,
  ListenStatus,
  SessionInfo,
  NoticeLevel,
  ServerEvent,
  Utterance,
  VoiceState,
} from "./types";

export type Notice = { id: number; level: NoticeLevel; text: string };

export type State = {
  connected: boolean;
  audio: AudioConfig | null;
  behavior: Behavior | null;
  keys: Keys;
  agents: AgentPreset[];
  configPath: string;
  sessions: SessionInfo[];
  /** The live (or ending) session. */
  currentId: string | null;
  /** Session shown in the main area. */
  viewId: string | null;
  listen: ListenStatus;
  voice: VoiceState | null;
  transcripts: Record<string, Utterance[]>;
  devices: Devices | null;
  notices: Notice[];
};

export type Action =
  | { type: "event"; event: ServerEvent }
  | { type: "connected"; connected: boolean }
  | { type: "view"; id: string }
  | { type: "dismiss"; id: number };

export const initialState: State = {
  connected: false,
  audio: null,
  behavior: null,
  keys: { send: "", stop: "" },
  agents: [],
  configPath: "",
  sessions: [],
  currentId: null,
  viewId: null,
  listen: "off",
  voice: null,
  transcripts: {},
  devices: null,
  notices: [],
};

const MAX_UTTERANCES = 5000;
const MAX_NOTICES = 5;
let noticeId = 0;

const upsert = (sessions: SessionInfo[], session: SessionInfo): SessionInfo[] =>
  sessions.some((m) => m.id === session.id)
    ? sessions.map((m) => (m.id === session.id ? session : m))
    : [...sessions, session];

const applyEvent = (state: State, event: ServerEvent): State => {
  switch (event.type) {
    case "snapshot":
      return {
        ...state,
        audio: event.audio,
        behavior: event.behavior,
        keys: event.keys,
        agents: event.agents,
        configPath: event.configPath,
        sessions: event.sessions,
        currentId: event.currentId,
        viewId: state.viewId ?? event.currentId ?? event.sessions.at(-1)?.id ?? null,
        listen: event.listen,
        voice: event.voice,
        transcripts: event.transcripts,
      };
    case "utterance": {
      const list = [...(state.transcripts[event.id] ?? []), event.utterance].slice(-MAX_UTTERANCES);
      return { ...state, transcripts: { ...state.transcripts, [event.id]: list } };
    }
    case "session": {
      const isNew = !state.sessions.some((m) => m.id === event.session.id);
      return {
        ...state,
        sessions: upsert(state.sessions, event.session),
        viewId: isNew ? event.session.id : state.viewId,
      };
    }
    case "session_removed": {
      const sessions = state.sessions.filter((m) => m.id !== event.id);
      const { [event.id]: _removed, ...transcripts } = state.transcripts;
      return {
        ...state,
        sessions,
        transcripts,
        viewId: state.viewId === event.id ? (sessions.at(-1)?.id ?? null) : state.viewId,
      };
    }
    case "current":
      return { ...state, currentId: event.id };
    case "listen":
      return { ...state, listen: event.status };
    case "audio":
      return { ...state, audio: event.audio };
    case "behavior":
      return { ...state, behavior: event.behavior };
    case "keys":
      return { ...state, keys: event.keys };
    case "voice": {
      const { type: _type, ...voice } = event;
      return { ...state, voice };
    }
    case "voice_activity":
      return state.voice === null
        ? state
        : { ...state, voice: { ...state.voice, speaking: event.speaking, queued: event.queued } };
    case "devices":
      return {
        ...state,
        devices: {
          speakers: event.speakers,
          microphones: event.microphones,
          virtual: event.virtual,
          defaults: event.defaults,
          warnings: event.warnings,
        },
      };
    case "levels":
    case "dirs":
      return state;
    case "notice":
      noticeId += 1;
      return {
        ...state,
        notices: [...state.notices, { id: noticeId, level: event.level, text: event.text }].slice(
          -MAX_NOTICES,
        ),
      };
    case "term":
    case "term_replay":
      return state;
  }
};

/** Reducer for everything except terminal contents. */
export const reducer = (state: State, action: Action): State => {
  switch (action.type) {
    case "event":
      return applyEvent(state, action.event);
    case "connected":
      return { ...state, connected: action.connected };
    case "view":
      return { ...state, viewId: action.id };
    case "dismiss":
      return { ...state, notices: state.notices.filter((n) => n.id !== action.id) };
  }
};
