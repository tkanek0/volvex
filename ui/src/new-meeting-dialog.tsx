import { useEffect, useRef, useState } from "react";
import type { Connection } from "./api";
import type { AgentPreset, DirList, NewMeeting } from "./types";

type Props = {
  agents: AgentPreset[];
  connection: Connection;
  configPath: string;
  onStart: (meeting: NewMeeting) => void;
  onClose: () => void;
};

/**
 * Dialog that starts a session: title, working directory and agent. The working directory
 * has no default: the user picks a recent or agent-trusted folder, or browses to another.
 */
export const NewMeetingDialog = ({ agents, connection, configPath, onStart, onClose }: Props) => {
  const [title, setTitle] = useState("");
  const [agent, setAgent] = useState(agents[0]?.name ?? "");
  const [known, setKnown] = useState<string[]>([]);
  const [workdir, setWorkdir] = useState<string | null>(null);
  /** The folder browser, open while choosing another folder. */
  const [browser, setBrowser] = useState<DirList | null>(null);
  const [error, setError] = useState("");
  /** Whether listings answer the folder browser (else the opening request for the known folders). */
  const browsing = useRef(false);
  const preset = agents.find((a) => a.name === agent);

  const browse = (path: string): void => {
    browsing.current = true;
    connection.send({ type: "list_dir", path });
  };

  // The known folders are read anew each time the dialog opens.
  useEffect(() => {
    const off = connection.onEvent((event) => {
      if (event.type !== "dirs") return;
      if (event.error !== undefined) {
        setError(event.error);
        return;
      }
      setError("");
      if (!browsing.current) {
        setKnown(event.known ?? []);
        if ((event.known ?? []).length === 0) setBrowser(event);
        return;
      }
      setBrowser(event);
      if (event.path) setWorkdir(event.path);
    });
    connection.send({ type: "list_dir", path: "" });
    return off;
  }, [connection]);

  const ready = workdir !== null && agent !== "";
  const start = (): void => {
    if (workdir === null) return;
    onStart({ title: title.trim(), workdir, agent });
    onClose();
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2>New session</h2>
        <label>
          Title
          <input
            autoFocus
            value={title}
            placeholder="e.g. Weekly sync, Login bug fix"
            onChange={(e) => setTitle(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && ready && start()}
          />
        </label>
        <div className="field">
          Working directory
          <span className={`dir-current ${workdir === null ? "unset" : ""}`}>{workdir ?? "Choose a folder"}</span>
        </div>
        {browser === null ? (
          <ul className="dir-list">
            {known.map((dir) => (
              <li key={dir}>
                <button className={dir === workdir ? "selected" : ""} onClick={() => setWorkdir(dir)}>
                  {dir}
                </button>
              </li>
            ))}
            <li>
              <button className="dir-other" onClick={() => browse(workdir ?? "")}>
                Choose another folder…
              </button>
            </li>
          </ul>
        ) : (
          <ul className="dir-list">
            {known.length > 0 && (
              <li>
                <button className="dir-other" onClick={() => setBrowser(null)}>
                  ← Recent and trusted folders
                </button>
              </li>
            )}
            {browser.parent !== null && browser.parent !== undefined && (
              <li>
                <button onClick={() => browse(browser.parent ?? "")}>..</button>
              </li>
            )}
            {(browser.entries ?? []).map((entry) => (
              <li key={entry.path}>
                <button onClick={() => browse(entry.path)}>{entry.name}</button>
              </li>
            ))}
          </ul>
        )}
        {error && <p className="warning">{error}</p>}
        <p className="hint">
          The agent works here and follows its rules (CLAUDE.md, AGENTS.md). Listed: folders used recently and
          folders trusted in Claude Code or Codex.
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
        </div>
        {preset && (
          <p className="hint">
            <code>{preset.command.join(" ")}</code>. Agents are defined in <code>{configPath}</code>.
          </p>
        )}
        <div className="modal-actions">
          <span className="spacer" />
          <button onClick={onClose}>Cancel</button>
          <button className="primary" disabled={!ready} onClick={start}>
            Start session
          </button>
        </div>
      </div>
    </div>
  );
};
