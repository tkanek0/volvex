import { useState } from "react";
import type { AgentPreset, NewMeeting, Recording } from "./types";

type Props = {
  agents: AgentPreset[];
  recording: Recording;
  configPath: string;
  onStart: (meeting: NewMeeting) => void;
  onClose: () => void;
};

/** Dialog that starts a meeting: title, record folder, agent and whether it may speak. */
export const NewMeetingDialog = ({ agents, recording, configPath, onStart, onClose }: Props) => {
  const [title, setTitle] = useState("");
  const [root, setRoot] = useState(recording.recent[0] ?? "");
  const [agent, setAgent] = useState(agents[0]?.name ?? "");
  const [speak, setSpeak] = useState(false);
  const preset = agents.find((a) => a.name === agent);
  const start = (): void => {
    onStart({ title: title.trim(), root: root.trim(), agent, speak });
    onClose();
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2>New meeting</h2>
        <label>
          Title
          <input
            autoFocus
            value={title}
            placeholder="e.g. Weekly sync"
            onChange={(e) => setTitle(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && agent && start()}
          />
        </label>
        <label>
          Record folder (root)
          <input
            list="recent-roots"
            value={root}
            placeholder={recording.defaultRoot}
            onChange={(e) => setRoot(e.target.value)}
          />
          <datalist id="recent-roots">
            {recording.recent.map((r) => (
              <option key={r} value={r} />
            ))}
          </datalist>
        </label>
        <p className="hint">
          A folder <code>&lt;root&gt;/&lt;date&gt;-&lt;title&gt;</code> receives the transcript and
          minutes. The agent works in the root, so it asks once per root whether to trust it.
          Empty = <code>{recording.defaultRoot}</code>.
        </p>
        <div className="row">
          <label>
            Agent
            <select value={agent} onChange={(e) => setAgent(e.target.value)}>
              {agents.map((a) => (
                <option key={a.name} value={a.name}>
                  {a.name}
                </option>
              ))}
            </select>
          </label>
          <label className="checkbox">
            <input type="checkbox" checked={speak} onChange={(e) => setSpeak(e.target.checked)} />
            Allow the agent to speak
          </label>
        </div>
        {preset && (
          <p className="hint">
            <code>{preset.command.join(" ")}</code> · answers when called{" "}
            {preset.aliases.map((a) => `“${a}”`).join(", ")}. Agents are defined in{" "}
            <code>{configPath}</code>.
          </p>
        )}
        <div className="modal-actions">
          <span className="spacer" />
          <button onClick={onClose}>Cancel</button>
          <button className="primary" disabled={!agent} onClick={start}>
            Start meeting
          </button>
        </div>
      </div>
    </div>
  );
};
