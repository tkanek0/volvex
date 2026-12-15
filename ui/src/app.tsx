import { useCallback, useEffect, useMemo, useReducer, useState } from "react";
import { connect } from "./api";
import { AudioSettings } from "./audio-settings";
import { MeetingList } from "./meeting-list";
import { NewMeetingDialog } from "./new-meeting-dialog";
import { initialState, reducer } from "./store";
import { TerminalPane } from "./terminal-pane";
import { display, matches, setBound } from "./keys";
import { createTerminals } from "./terminals";
import { TranscriptPane } from "./transcript-pane";
import type { ListenStatus, TalkMode, Utterance } from "./types";

const LISTEN_LABEL: Record<ListenStatus, string> = {
  off: "Resume listening",
  loading: "Loading model…",
  on: "Pause listening",
  stopping: "Finishing…",
};

const NO_UTTERANCES: Utterance[] = [];

const TALK_MODES: { mode: TalkMode; label: string; title: string }[] = [
  { mode: "off", label: "Off", title: "The agent never talks; it replies in its terminal" },
  { mode: "auto", label: "Auto", title: "The agent talks after it is addressed or Talk now, then goes back to listening" },
  { mode: "always", label: "Always", title: "Every utterance goes to the agent at once and it may talk (one-to-one use)" },
];

/** Rough terminal size for a new agent, before its pane can measure itself. */
const estimateTerminalSize = (): { cols: number; rows: number } => {
  const stack = document.querySelector<HTMLElement>(".terminal-stack");
  const width = stack?.clientWidth ?? 900;
  const height = stack?.clientHeight ?? 600;
  return { cols: Math.max(60, Math.floor(width / 7.8)), rows: Math.max(20, Math.floor(height / 17)) };
};

/** Root component: wires the server connection, terminals and panes together. */
export const App = () => {
  const connection = useMemo(connect, []);
  const terminals = useMemo(() => createTerminals(connection), [connection]);
  const [state, dispatch] = useReducer(reducer, initialState);
  const [dialog, setDialog] = useState<"none" | "audio" | "meeting">("none");

  useEffect(() => {
    const offEvent = connection.onEvent((event) => {
      if (event.type === "term") terminals.write(event.id, event.data);
      else if (event.type === "term_replay") terminals.reset(event.id, event.data);
      else {
        if (event.type === "meeting_removed") terminals.dispose(event.id);
        dispatch({ type: "event", event });
      }
    });
    const offStatus = connection.onStatus((connected) => dispatch({ type: "connected", connected }));
    return () => {
      offEvent();
      offStatus();
    };
  }, [connection, terminals]);

  const current = state.meetings.find((m) => m.id === state.currentId) ?? null;
  const live = current?.state === "live";
  const agentRunning = live && current?.agentState === "running";
  const talkNow = useCallback(() => connection.send({ type: "talk_now" }), [connection]);
  const stopSpeech = useCallback(() => connection.send({ type: "stop_speech" }), [connection]);
  const { keys } = state;

  useEffect(() => {
    setBound([keys.talk, keys.stop]);
    const onKey = (e: KeyboardEvent): void => {
      if ((e.target as HTMLElement | null)?.closest(".key-capture")) return;
      const action = matches(e, keys.talk) ? talkNow : matches(e, keys.stop) ? stopSpeech : null;
      if (action !== null) {
        e.preventDefault();
        action();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [keys, talkNow, stopSpeech]);

  useEffect(() => {
    // Info notices fade on their own; errors stay until dismissed.
    const timers = state.notices
      .filter((n) => n.level === "info")
      .map((n) => window.setTimeout(() => dispatch({ type: "dismiss", id: n.id }), 6000));
    return () => timers.forEach(window.clearTimeout);
  }, [state.notices]);

  const refreshDevices = useCallback(() => connection.send({ type: "get_devices" }), [connection]);
  const viewed = state.meetings.find((m) => m.id === state.viewId) ?? null;

  return (
    <div className="app">
      <header className="topbar">
        <span className="logo">
          Vol<span>vex</span>
        </span>
        <span className={`conn ${state.connected ? "ok" : "down"}`}>
          {state.connected ? "connected" : "reconnecting…"}
        </span>
        <span className="spacer" />
        {current && (
          <span className="live-target">
            {current.state === "live" ? "● " : ""}
            {current.title} · {current.agent}
            {current.agentState === "running" && (current.channel ? " · channel" : " · terminal")}
            {current.pending.length > 0 && " · sending…"}
          </span>
        )}
        <button
          className={state.listen === "on" ? "listening" : ""}
          disabled={!live || state.listen === "loading" || state.listen === "stopping"}
          onClick={() => connection.send({ type: "listen", on: state.listen === "off" })}
        >
          {state.listen === "on" && <span className="rec-dot" />}
          {LISTEN_LABEL[state.listen]}
        </button>
        {state.behavior !== null && (
          <span className="segmented" title="When the agent may talk in the meeting">
            <span className="segmented-label">Talk</span>
            {TALK_MODES.map(({ mode, label, title }) => (
              <button
                key={mode}
                className={state.behavior?.talk === mode ? "on" : ""}
                title={title}
                onClick={() => connection.send({ type: "set_behavior", behavior: { talk: mode } })}
              >
                {label}
              </button>
            ))}
          </span>
        )}
        {live && (
          <span className={`mode-badge ${current?.talking ? "talk" : ""}`}>
            {current?.talking ? "● Talk" : "● Listen"}
          </span>
        )}
        {state.voice?.speaking || (state.voice?.queued ?? 0) > 0 ? (
          <button className="danger" onClick={stopSpeech} title={`Stop the agent's voice (${display(keys.stop)})`}>
            ■ Speaking{(state.voice?.queued ?? 0) > 0 ? ` (+${state.voice?.queued})` : ""} – stop
          </button>
        ) : null}
        <button
          className="primary"
          disabled={!agentRunning}
          onClick={talkNow}
          title="Enter Talk and send the latest utterances to the agent"
        >
          Talk now{keys.talk && ` (${display(keys.talk)})`}
        </button>
        <button onClick={() => setDialog("audio")} disabled={state.audio === null}>
          Settings
        </button>
      </header>
      <div className="body">
        <MeetingList
          meetings={state.meetings}
          currentId={state.currentId}
          viewId={state.viewId}
          onView={(id) => dispatch({ type: "view", id })}
          onNew={() => setDialog("meeting")}
        />
        <TerminalPane
          meetings={state.meetings}
          viewId={state.viewId}
          terminals={terminals}
          connection={connection}
        />
        <TranscriptPane
          utterances={(viewed && state.transcripts[viewed.id]) || NO_UTTERANCES}
        />
      </div>
      <footer className="statusbar">
        <span>
          Meeting audio: <b>{state.audio?.speaker || "default speaker"}</b>
        </span>
        <span>
          Mic: <b>{state.audio?.mic || "default microphone"}</b>
        </span>
        <span>
          Language: <b>{state.audio?.language ?? "—"}</b>
        </span>
        <span className="spacer" />
        {viewed && (
          <span>
            Record: <b>{viewed.dir}</b>
          </span>
        )}
      </footer>
      <div className="notices">
        {state.notices.map((n) => (
          <div key={n.id} className={`notice ${n.level}`} onClick={() => dispatch({ type: "dismiss", id: n.id })}>
            <pre>{n.text}</pre>
          </div>
        ))}
      </div>
      {dialog === "audio" && state.audio !== null && state.behavior !== null && (
        <AudioSettings
          audio={state.audio}
          behavior={state.behavior}
          keys={state.keys}
          voice={state.voice}
          devices={state.devices}
          configPath={state.configPath}
          onChangeAudio={(audio) => connection.send({ type: "set_audio", audio })}
          onChangeBehavior={(behavior) => connection.send({ type: "set_behavior", behavior })}
          onChangeKeys={(keys) => connection.send({ type: "set_keys", keys })}
          onChangeVoice={(voice) => connection.send({ type: "set_voice", voice })}
          onTestVoice={() => connection.send({ type: "test_voice" })}
          onClose={() => setDialog("none")}
          onRefreshDevices={refreshDevices}
        />
      )}
      {dialog === "meeting" && (
        <NewMeetingDialog
          agents={state.agents}
          recording={state.recording}
          configPath={state.configPath}
          onStart={(meeting) => connection.send({ type: "start_meeting", ...meeting, ...estimateTerminalSize() })}
          onClose={() => setDialog("none")}
        />
      )}
    </div>
  );
};
