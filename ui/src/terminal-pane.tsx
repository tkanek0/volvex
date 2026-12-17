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
  const busy = sessions.some((m) => m.state !== "ended");

  const resume = (id: string): void => {
    const size = terminals.fit(id) ?? { cols: 120, rows: 40 };
    terminals.reset(id, "");
    connection.send({ type: "resume_session", id, ...size });
  };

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
            <span className="agent-state">Wrapping up: agree on the records with the agent, by voice or below</span>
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
          {speaking !== null && viewed.state !== "ended" && (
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
            <>
              <button
                disabled={busy}
                title={
                  busy
                    ? "End the current session first."
                    : "Make this session live again: the agent continues its conversation and the transcript continues."
                }
                onClick={() => resume(viewed.id)}
              >
                Resume
              </button>
              <button
                title={viewed.archived ? "Move back to the session list." : "Move to the archive under the session list."}
                onClick={() => connection.send({ type: "archive_session", id: viewed.id, archived: !viewed.archived })}
              >
                {viewed.archived ? "Unarchive" : "Archive"}
              </button>
            </>
          )}
        </header>
      )}
      <div className="terminal-stack">
        {/* Terminals of ended sessions are created only once viewed: the list keeps them all. */}
        {sessions
          .filter((m) => m.id === viewId || m.state !== "ended")
          .map((m) => (
            <TerminalHost
              key={m.id}
              id={m.id}
              visible={m.id === viewId}
              ended={m.state === "ended"}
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
        Volvex asks the agent to wrap up: it proposes which records to keep and where, following the working
        directory's rules, writes them once you agree (by voice or in its terminal), and then closes the session.
        Listening goes on until then.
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

type HostProps = { id: string; visible: boolean; ended: boolean; terminals: Terminals; connection: Connection };

const TerminalHost = ({ id, visible, ended, terminals, connection }: HostProps) => {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (ref.current !== null) terminals.mount(id, ref.current);
  }, [id, terminals]);

  useEffect(() => terminals.setInput(id, !ended), [id, ended, terminals]);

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

  return (
    <div
      ref={ref}
      className={`terminal-host ${ended ? "ended" : ""}`}
      style={{ display: visible ? "block" : "none" }}
    />
  );
};
