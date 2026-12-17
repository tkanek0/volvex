import { useEffect, useRef, useState } from "react";
import type { Connection } from "./api";
import type { Terminals } from "./terminals";
import type { SessionInfo } from "./types";

type Props = {
  sessions: SessionInfo[];
  viewId: string | null;
  terminals: Terminals;
  connection: Connection;
  /** Sentences queued after the current one while the agent speaks, or null when silent. */
  speaking: number | null;
  stopTitle: string;
  onStopSpeech: () => void;
};

/** Center pane: the viewed session's agent terminal, its state, and controls to end it. */
export const TerminalPane = ({
  sessions,
  viewId,
  terminals,
  connection,
  speaking,
  stopTitle,
  onStopSpeech,
}: Props) => {
  const viewed = sessions.find((m) => m.id === viewId) ?? null;
  const [confirmEnd, setConfirmEnd] = useState(false);

  return (
    <main className="terminal-pane">
      {viewed !== null && (
        <header className="pane-header">
          <span className="pane-title" title={viewed.title}>
            {viewed.title}
          </span>
          <span className={`agent-badge ${viewed.kind}`}>{viewed.agent}</span>
          {viewed.state === "live" && (
            <span className="agent-state">
              {viewed.agentState === "running" ? (viewed.channel ? "channel" : "terminal") : "agent exited"}
              {" · "}
              <span className={`mode-badge ${viewed.talking ? "talk" : ""}`}>
                {viewed.talking ? "● Talk" : "● Listen"}
              </span>
              {viewed.pending.length > 0 && " · sending…"}
            </span>
          )}
          {viewed.state === "ending" && viewed.wrap === "wrapping" && (
            <span className="agent-state">Wrapping up: agree on the records with the agent below</span>
          )}
          <code
            className="pane-record"
            title={`Working directory: ${viewed.workdir}\nTranscript: ${viewed.dir}${
              viewed.saved.length > 0 ? `\nSaved at the wrap-up:\n${viewed.saved.join("\n")}` : ""
            }`}
          >
            {viewed.workdir}
          </code>
          <span className="spacer" />
          {speaking !== null && (
            <button className="danger" onClick={onStopSpeech} title={stopTitle}>
              ■ Speaking{speaking > 0 ? ` (+${speaking})` : ""} – stop
            </button>
          )}
          {viewed.state === "live" && (
            <button className="danger" onClick={() => setConfirmEnd(true)}>
              End session
            </button>
          )}
          {viewed.state === "ending" && (
            <button
              className="danger"
              title="Close the session and the agent without waiting for the wrap-up."
              onClick={() => connection.send({ type: "finish_now", id: viewed.id })}
            >
              Finish now
            </button>
          )}
          {viewed.state === "ended" && (
            <button onClick={() => connection.send({ type: "remove_session", id: viewed.id })}>
              Remove from list
            </button>
          )}
        </header>
      )}
      <div className="terminal-stack">
        {sessions.map((m) => (
          <TerminalHost
            key={m.id}
            id={m.id}
            visible={m.id === viewId}
            terminals={terminals}
            connection={connection}
          />
        ))}
        {viewed !== null && confirmEnd && (
          <EndDialog
            agentRunning={viewed.agentState === "running"}
            onEnd={(wrapUp) => {
              connection.send({ type: "end_session", wrapUp });
              setConfirmEnd(false);
            }}
            onClose={() => setConfirmEnd(false)}
          />
        )}
        {viewed === null && (
          <div className="placeholder">
            Start one with “New session”. Its agent runs here as in a normal terminal;
            answer the agent's own dialogs (folder trust, updates, approvals) here.
          </div>
        )}
      </div>
    </main>
  );
};

type EndProps = { agentRunning: boolean; onEnd: (wrapUp: boolean) => void; onClose: () => void };

/** Confirms ending the session, normally with a wrap-up by the agent. */
const EndDialog = ({ agentRunning, onEnd, onClose }: EndProps) => (
  <div className="modal-backdrop" onClick={onClose}>
    <div className="modal confirm" onClick={(e) => e.stopPropagation()}>
      <h2>End this session?</h2>
      <p className="hint">
        Volvex stops listening and asks the agent to wrap up: it proposes which records to keep and where,
        following the working directory's rules, writes them once you agree in its terminal, and then closes
        the session.
      </p>
      <div className="modal-actions">
        <button onClick={() => onEnd(false)} title="Close the session and the agent now, keeping only the transcript.">
          End without wrap-up
        </button>
        <span className="spacer" />
        <button onClick={onClose}>Cancel</button>
        <button className="primary" autoFocus disabled={!agentRunning} onClick={() => onEnd(true)}>
          End &amp; wrap up
        </button>
      </div>
    </div>
  </div>
);

type HostProps = { id: string; visible: boolean; terminals: Terminals; connection: Connection };

const TerminalHost = ({ id, visible, terminals, connection }: HostProps) => {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (ref.current !== null) terminals.mount(id, ref.current);
  }, [id, terminals]);

  useEffect(() => {
    if (!visible || ref.current === null) return;
    const resize = (): void => {
      const size = terminals.fit(id);
      if (size !== null) connection.send({ type: "term_resize", id, ...size });
    };
    resize();
    terminals.focus(id);
    const observer = new ResizeObserver(resize);
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [id, visible, terminals, connection]);

  return <div ref={ref} className="terminal-host" style={{ display: visible ? "block" : "none" }} />;
};
