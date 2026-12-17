import { useCallback, useEffect, useMemo, useReducer, useState } from "react";
import { connect } from "./api";
import { SettingsDialog } from "./settings-dialog";
import { SessionList } from "./session-list";
import { NewSessionDialog } from "./new-session-dialog";
import { useLayout } from "./layout";
import { SideResizer, SideToggle } from "./side-panes";
import { initialState, reducer } from "./store";
import { TerminalPane } from "./terminal-pane";
import { display, matches, setBound } from "./keys";
import { createTerminals } from "./terminals";
import { TranscriptPane } from "./transcript-pane";
import type { TalkMode, Utterance } from "./types";

const NO_UTTERANCES: Utterance[] = [];

const TALK_MODES: { mode: TalkMode; label: string; title: string }[] = [
  { mode: "off", label: "Off", title: "Always Listen: the agent never talks; it replies in its terminal" },
  { mode: "auto", label: "Auto", title: "Talk after a keyword or Send now, then back to Listen; when unsure, the agent stays silent" },
  { mode: "always", label: "Always", title: "Always Talk: the agent answers every turn; when unsure, it speaks" },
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
  const [dialog, setDialog] = useState<"none" | "audio" | "session">("none");
  const layout = useLayout();

  useEffect(() => {
    const offEvent = connection.onEvent((event) => {
      if (event.type === "term") terminals.write(event.id, event.data);
      else if (event.type === "term_replay") terminals.reset(event.id, event.data);
      else dispatch({ type: "event", event });
    });
    const offStatus = connection.onStatus((connected) => dispatch({ type: "connected", connected }));
    return () => {
      offEvent();
      offStatus();
    };
  }, [connection, terminals]);

  const current = state.sessions.find((m) => m.id === state.currentId) ?? null;
  const live = current?.state === "live";
  const agentRunning = live && current?.agentState === "running";
  const send = useCallback(() => connection.send({ type: "send" }), [connection]);
  const stopSpeech = useCallback(() => connection.send({ type: "stop_speech" }), [connection]);
  const { keys } = state;

  useEffect(() => {
    setBound([keys.send, keys.stop]);
    const onKey = (e: KeyboardEvent): void => {
      if ((e.target as HTMLElement | null)?.closest(".key-capture")) return;
      const action = matches(e, keys.send) ? send : matches(e, keys.stop) ? stopSpeech : null;
      if (action !== null) {
        e.preventDefault();
        action();
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [keys, send, stopSpeech]);

  useEffect(() => {
    // Info notices fade on their own; errors stay until dismissed.
    const timers = state.notices
      .filter((n) => n.level === "info")
      .map((n) => window.setTimeout(() => dispatch({ type: "dismiss", id: n.id }), 6000));
    return () => timers.forEach(window.clearTimeout);
  }, [state.notices]);

  const loaded = state.viewId === null || state.viewId in state.transcripts;
  useEffect(() => {
    if (state.connected && !loaded && state.viewId !== null) {
      connection.send({ type: "load_transcript", id: state.viewId });
    }
  }, [connection, state.connected, state.viewId, loaded]);

  const refreshDevices = useCallback(() => connection.send({ type: "get_devices" }), [connection]);
  const viewed = state.sessions.find((m) => m.id === state.viewId) ?? null;

  return (
    <div className={`app ${state.connected ? "" : "offline"}`}>
      <header className="topbar">
        <span className="logo">
          Vol<span>vex</span>
        </span>
        <span className="spacer" />
        <span className="segmented" title="When the agent may talk: Off stays in Listen, Auto moves between Listen and Talk, Always stays in Talk">
          <span className="segmented-label">Talk mode</span>
          {TALK_MODES.map(({ mode, label, title }) => (
            <button
              key={mode}
              title={title}
              className={state.behavior?.talk === mode ? "on" : ""}
              disabled={state.behavior === null}
              onClick={() => connection.send({ type: "set_behavior", behavior: { talk: mode } })}
            >
              {label}
            </button>
          ))}
        </span>
        <button onClick={() => setDialog("audio")} disabled={state.audio === null}>
          Settings
        </button>
        <SideToggle side="left" label="sessions" />
        <SideToggle side="right" label="transcript" />
      </header>
      {!state.connected && <div className="offline-banner">Disconnected from Volvex — reconnecting…</div>}
      <div
        className="body"
        style={{
          gridTemplateColumns: `${layout.leftOpen ? `${layout.leftWidth}px 4px ` : ""}minmax(0, 1fr)${
            layout.rightOpen ? ` 4px ${layout.rightWidth}px` : ""
          }`,
        }}
      >
        {layout.leftOpen && (
          <>
            <SessionList
              sessions={state.sessions}
              currentId={state.currentId}
              viewId={state.viewId}
              onView={(id) => dispatch({ type: "view", id })}
              onArchive={(id, archived) => connection.send({ type: "archive_session", id, archived })}
              onNew={() => setDialog("session")}
            />
            <SideResizer side="left" />
          </>
        )}
        <TerminalPane
          sessions={state.sessions}
          viewId={state.viewId}
          terminals={terminals}
          connection={connection}
          speaking={state.voice?.speaking || (state.voice?.queued ?? 0) > 0 ? (state.voice?.queued ?? 0) : null}
          stopTitle={`Stop the agent's voice (${display(keys.stop)})`}
          onStopSpeech={stopSpeech}
        />
        {layout.rightOpen && (
          <>
            <SideResizer side="right" />
            <TranscriptPane
              utterances={(viewed && state.transcripts[viewed.id]) || NO_UTTERANCES}
              listen={state.listen}
              canListen={viewed !== null && viewed.id === state.currentId}
              onListen={(on) => connection.send({ type: "listen", on })}
              canSend={agentRunning && viewed?.id === current?.id}
              onSend={send}
            />
          </>
        )}
      </div>
      <footer className="statusbar">
        <span>
          Others' voice: <b>{state.audio?.speaker || "default speaker"}</b>
        </span>
        <span>
          Your voice: <b>{state.audio?.mic || "default microphone"}</b>
        </span>
        <span>
          Language: <b>{state.audio?.language ?? "—"}</b>
        </span>
      </footer>
      <div className="notices">
        {state.notices.map((n) => (
          <div key={n.id} className={`notice ${n.level}`} onClick={() => dispatch({ type: "dismiss", id: n.id })}>
            <pre>{n.text}</pre>
          </div>
        ))}
      </div>
      {dialog === "audio" && state.audio !== null && state.behavior !== null && (
        <SettingsDialog
          audio={state.audio}
          behavior={state.behavior}
          keys={state.keys}
          voice={state.voice}
          devices={state.devices}
          listen={state.listen}
          connection={connection}
          onChangeAudio={(audio) => connection.send({ type: "set_audio", audio })}
          onChangeBehavior={(behavior) => connection.send({ type: "set_behavior", behavior })}
          onChangeKeys={(keys) => connection.send({ type: "set_keys", keys })}
          onChangeVoice={(voice) => connection.send({ type: "set_voice", voice })}
          onTestVoice={() => connection.send({ type: "test_voice" })}
          onClose={() => setDialog("none")}
          onRefreshDevices={refreshDevices}
        />
      )}
      {dialog === "session" && (
        <NewSessionDialog
          agents={state.agents}
          connection={connection}
          configPath={state.configPath}
          onStart={(session) => connection.send({ type: "start_session", ...session, ...estimateTerminalSize() })}
          onClose={() => setDialog("none")}
        />
      )}
    </div>
  );
};
