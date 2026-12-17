import type { SessionInfo } from "./types";

type Props = {
  sessions: SessionInfo[];
  currentId: string | null;
  viewId: string | null;
  onView: (id: string) => void;
  onArchive: (id: string, archived: boolean) => void;
  onNew: () => void;
};

const STATE_LABEL: Record<SessionInfo["state"], string> = {
  live: "LIVE",
  ending: "ending",
  ended: "ended",
};

const WRAP_LABEL: Record<SessionInfo["wrap"], string> = {
  none: "",
  wrapping: "wrapping up…",
  done: "wrapped up",
  skipped: "no wrap-up",
  unfinished: "wrap-up unfinished",
};

const day = (seconds: number): string =>
  new Date(seconds * 1000).toLocaleString([], {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });

type ItemProps = {
  session: SessionInfo;
  viewed: boolean;
  onView: (id: string) => void;
  onArchive: (id: string, archived: boolean) => void;
};

const SessionItem = ({ session: m, viewed, onView, onArchive }: ItemProps) => (
  <li className={`session ${viewed ? "viewed" : ""} ${m.state}`} onClick={() => onView(m.id)}>
    <span className={`agent-badge ${m.kind}`}>{m.kind === "claude" ? "Claude" : "Codex"}</span>
    <span className="session-name">{m.title}</span>
    <span className={`state-badge ${m.state}`}>{STATE_LABEL[m.state]}</span>
    {m.state === "ended" ? (
      <button
        className="archive-button"
        title={m.archived ? "Move back to the session list." : "Move to the archive under the session list."}
        onClick={(e) => {
          e.stopPropagation();
          onArchive(m.id, !m.archived);
        }}
      >
        {m.archived ? "Unarchive" : "Archive"}
      </button>
    ) : (
      <span />
    )}
    <span className="session-meta">
      {day(m.startedAt)} · {m.agent}
      {WRAP_LABEL[m.wrap] && ` · ${WRAP_LABEL[m.wrap]}`}
    </span>
  </li>
);

/** Sidebar: sessions, newest last, with archived ones folded below, and the button to start one. */
export const SessionList = ({ sessions, currentId, viewId, onView, onArchive, onNew }: Props) => {
  const active = sessions.filter((m) => !m.archived);
  const archived = sessions.filter((m) => m.archived);
  return (
    <aside className="sidebar">
      <div className="sidebar-actions">
        <button className="primary wide" disabled={currentId !== null} onClick={onNew}>
          New session
        </button>
      </div>
      <h2>Sessions</h2>
      <ul className="session-list">
        {active.map((m) => (
          <SessionItem key={m.id} session={m} viewed={m.id === viewId} onView={onView} onArchive={onArchive} />
        ))}
        {active.length === 0 && <li className="empty">No sessions yet.</li>}
      </ul>
      {archived.length > 0 && (
        <details className="archive">
          <summary>Archived ({archived.length})</summary>
          <ul className="session-list">
            {archived.map((m) => (
              <SessionItem key={m.id} session={m} viewed={m.id === viewId} onView={onView} onArchive={onArchive} />
            ))}
          </ul>
        </details>
      )}
    </aside>
  );
};
