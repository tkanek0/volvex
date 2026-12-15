import type { MeetingInfo } from "./types";

type Props = {
  meetings: MeetingInfo[];
  currentId: string | null;
  viewId: string | null;
  onView: (id: string) => void;
  onNew: () => void;
};

const STATE_LABEL: Record<MeetingInfo["state"], string> = {
  live: "LIVE",
  ending: "ending",
  ended: "ended",
};

const MINUTES_LABEL: Record<MeetingInfo["minutes"], string> = {
  none: "",
  writing: "writing minutes…",
  done: "minutes saved",
  skipped: "no minutes",
  failed: "minutes failed",
};

const day = (seconds: number): string =>
  new Date(seconds * 1000).toLocaleString([], {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });

/** Sidebar: meetings of this run, newest last, and the button to start one. */
export const MeetingList = ({ meetings, currentId, viewId, onView, onNew }: Props) => (
  <aside className="sidebar">
    <div className="sidebar-actions">
      <button className="primary wide" disabled={currentId !== null} onClick={onNew}>
        New meeting
      </button>
    </div>
    <h2>Meetings</h2>
    <ul className="session-list">
      {meetings.map((m) => (
        <li
          key={m.id}
          className={`session ${m.id === viewId ? "viewed" : ""} ${m.state}`}
          onClick={() => onView(m.id)}
        >
          <span className={`agent-badge ${m.kind}`}>{m.kind === "claude" ? "Claude" : "Codex"}</span>
          <span className="session-name">{m.title}</span>
          <span className={`state-badge ${m.state}`}>{STATE_LABEL[m.state]}</span>
          <span className="session-meta">
            {day(m.startedAt)} · {m.agent}
            {MINUTES_LABEL[m.minutes] && ` · ${MINUTES_LABEL[m.minutes]}`}
          </span>
        </li>
      ))}
      {meetings.length === 0 && <li className="empty">No meetings yet.</li>}
    </ul>
  </aside>
);
