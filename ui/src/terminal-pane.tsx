import { useEffect, useRef, useState } from "react";
import type { Connection } from "./api";
import type { Terminals } from "./terminals";
import type { MeetingInfo } from "./types";

type Props = {
  meetings: MeetingInfo[];
  viewId: string | null;
  terminals: Terminals;
  connection: Connection;
  /** Sentences queued after the current one while the agent speaks, or null when silent. */
  speaking: number | null;
  stopTitle: string;
  onStopSpeech: () => void;
};

/** Center pane: the viewed meeting's agent terminal, its state, and controls to end it. */
export const TerminalPane = ({
  meetings,
  viewId,
  terminals,
  connection,
  speaking,
  stopTitle,
  onStopSpeech,
}: Props) => {
  const viewed = meetings.find((m) => m.id === viewId) ?? null;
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
          <code className="pane-record" title={`Record: ${viewed.dir}`}>
            {viewed.dir}
          </code>
          <span className="spacer" />
          {speaking !== null && (
            <button className="danger" onClick={onStopSpeech} title={stopTitle}>
              ■ Speaking{speaking > 0 ? ` (+${speaking})` : ""} – stop
            </button>
          )}
          {viewed.state === "live" && !confirmEnd && (
            <button className="danger" onClick={() => setConfirmEnd(true)}>
              End meeting
            </button>
          )}
          {viewed.state === "live" && confirmEnd && (
            <>
              <button
                className="primary"
                disabled={viewed.agentState !== "running"}
                onClick={() => {
                  connection.send({ type: "end_meeting", minutes: true });
                  setConfirmEnd(false);
                }}
              >
                End &amp; write minutes
              </button>
              <button
                onClick={() => {
                  connection.send({ type: "end_meeting", minutes: false });
                  setConfirmEnd(false);
                }}
              >
                End without minutes
              </button>
              <button onClick={() => setConfirmEnd(false)}>Cancel</button>
            </>
          )}
          {viewed.state === "ending" && (
            <button className="danger" onClick={() => connection.send({ type: "finish_now", id: viewed.id })}>
              Finish now
            </button>
          )}
          {viewed.state === "ended" && (
            <button onClick={() => connection.send({ type: "remove_meeting", id: viewed.id })}>
              Remove from list
            </button>
          )}
        </header>
      )}
      <div className="terminal-stack">
        {meetings.map((m) => (
          <TerminalHost
            key={m.id}
            id={m.id}
            visible={m.id === viewId}
            terminals={terminals}
            connection={connection}
          />
        ))}
        {viewed === null && (
          <div className="placeholder">
            Start a meeting with “New meeting”. Its agent runs here as in a normal terminal;
            answer the agent's own dialogs (folder trust, updates, approvals) here.
          </div>
        )}
      </div>
    </main>
  );
};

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
