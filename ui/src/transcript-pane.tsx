import { useEffect, useRef, useState } from "react";
import type { ListenStatus, Utterance } from "./types";

const LABEL: Record<Utterance["speaker"], string> = { me: "me", others: "others", ai: "AI" };

const LISTEN_LABEL: Record<ListenStatus, string> = {
  off: "Resume listening",
  loading: "Loading model…",
  on: "Pause listening",
  stopping: "Finishing…",
};

const BOTTOM_SLACK_PX = 8;

const clock = (seconds: number): string =>
  new Date(seconds * 1000).toLocaleTimeString([], { hour12: false });

type Props = {
  utterances: Utterance[];
  listen: ListenStatus;
  /** Whether the viewed session is the live one (or its wrap-up), whose listening can be paused. */
  canListen: boolean;
  onListen: (on: boolean) => void;
  /** Whether this is the live session and its agent runs. */
  canSend: boolean;
  onSend: () => void;
};

/**
 * Right pane: the session transcript, with listening above it and following and Send now below.
 * Instructions to the agent are typed in its terminal.
 */
export const TranscriptPane = ({ utterances, listen, canListen, onListen, canSend, onSend }: Props) => {
  const list = useRef<HTMLDivElement>(null);
  const [follow, setFollow] = useState(true);

  useEffect(() => {
    // While following, always show the newest line; otherwise never move the view.
    const el = list.current;
    if (follow && el !== null) el.scrollTop = el.scrollHeight;
  }, [utterances, follow]);

  const onScroll = (): void => {
    // Scrolling away from the newest line stops following.
    const el = list.current;
    if (follow && el !== null && el.scrollHeight - el.scrollTop - el.clientHeight > BOTTOM_SLACK_PX) {
      setFollow(false);
    }
  };

  return (
    <section className="transcript-pane">
      <div className="pane-header">
        <h2>Transcript</h2>
      </div>
      {canListen && (
        <div className="pane-toolbar">
          <button
            className={listen === "on" ? "listening" : ""}
            disabled={listen === "loading" || listen === "stopping"}
            onClick={() => onListen(listen === "off")}
          >
            {listen === "on" && <span className="rec-dot" />}
            {LISTEN_LABEL[listen]}
          </button>
        </div>
      )}
      <div className="transcript" ref={list} onScroll={onScroll}>
        {utterances.map((u) => (
          <div key={u.seq} className={`utterance ${u.speaker}`}>
            <span className="utterance-time">{clock(u.started_at)}</span>
            <span className={`speaker ${u.speaker}`}>{LABEL[u.speaker]}</span>
            <span className="utterance-text">{u.text}</span>
          </div>
        ))}
        {utterances.length === 0 && <div className="empty">Nothing transcribed yet.</div>}
      </div>
      <div className="pane-footer">
        <label className={`toggle small ${follow ? "on" : ""}`} title="Keep the newest line in view">
          <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
          Follow latest
        </label>
        <span className="spacer" />
        <button
          className="primary"
          disabled={!canSend}
          onClick={onSend}
          title="Enter Talk and send the latest utterances to the agent now"
        >
          Send now
        </button>
      </div>
    </section>
  );
};
