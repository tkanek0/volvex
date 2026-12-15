import { useEffect, useRef, useState } from "react";
import type { Utterance } from "./types";

const LABEL: Record<Utterance["speaker"], string> = { me: "me", others: "others", ai: "AI" };

const clock = (seconds: number): string =>
  new Date(seconds * 1000).toLocaleTimeString([], { hour12: false });

const FOLLOW_KEY = "volvex.followTranscript";

const loadFollow = (): boolean => localStorage.getItem(FOLLOW_KEY) !== "false";

type Props = {
  utterances: Utterance[];
};

/** Right pane: the meeting transcript. Instructions to the agent are typed in its terminal. */
export const TranscriptPane = ({ utterances }: Props) => {
  const end = useRef<HTMLDivElement>(null);
  const [follow, setFollow] = useState(loadFollow);

  useEffect(() => {
    // While following, always show the newest line; otherwise never move the view.
    if (follow) end.current?.scrollIntoView({ block: "end" });
  }, [utterances, follow]);

  const toggleFollow = (on: boolean): void => {
    setFollow(on);
    localStorage.setItem(FOLLOW_KEY, String(on));
  };

  return (
    <section className="transcript-pane">
      <div className="pane-header">
        <h2>Transcript</h2>
        <label className={`toggle small ${follow ? "on" : ""}`} title="Always scroll to the newest line">
          <input type="checkbox" checked={follow} onChange={(e) => toggleFollow(e.target.checked)} />
          Follow latest
        </label>
      </div>
      <div className="transcript">
        {utterances.map((u) => (
          <div key={u.seq} className={`utterance ${u.speaker}`}>
            <span className="utterance-time">{clock(u.started_at)}</span>
            <span className={`speaker ${u.speaker}`}>{LABEL[u.speaker]}</span>
            <span className="utterance-text">{u.text}</span>
          </div>
        ))}
        {utterances.length === 0 && <div className="empty">Nothing transcribed yet.</div>}
        <div ref={end} />
      </div>
    </section>
  );
};
