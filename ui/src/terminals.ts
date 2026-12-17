import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import type { Connection } from "./api";
import { isBound } from "./keys";


type Entry = { term: Terminal; fit: FitAddon; host: HTMLDivElement | null };

/**
 * Keeps one xterm.js terminal per session outside React, so that terminal output
 * (which can be heavy) never causes re-renders.
 */
export type Terminals = {
  write: (id: string, data: string) => void;
  reset: (id: string, data: string) => void;
  mount: (id: string, host: HTMLDivElement) => void;
  fit: (id: string) => { cols: number; rows: number } | null;
  focus: (id: string) => void;
  /** Accept typing, or not once the session's agent is gone. */
  setInput: (id: string, on: boolean) => void;
};

/** Create the terminal registry; input typed into a terminal goes to its session. */
export const createTerminals = (connection: Connection): Terminals => {
  const entries = new Map<string, Entry>();

  const get = (id: string): Entry => {
    let entry = entries.get(id);
    if (entry === undefined) {
      const term = new Terminal({
        fontFamily: "Cascadia Mono, Consolas, 'Courier New', monospace",
        fontSize: 13,
        cursorBlink: true,
        scrollback: 5000,
        theme: { background: "#14161a", foreground: "#d8dde6", cursor: "#f5c451", selectionBackground: "#3a4152" },
      });
      const fit = new FitAddon();
      term.loadAddon(fit);
      term.attachCustomKeyEventHandler((e) => !isBound(e)); // window shortcuts win
      term.onData((data) => connection.send({ type: "term_input", id, data }));
      entry = { term, fit, host: null };
      entries.set(id, entry);
    }
    return entry;
  };

  return {
    write: (id, data) => get(id).term.write(data),
    reset: (id, data) => {
      const { term } = get(id);
      term.reset();
      term.write(data);
    },
    mount: (id, host) => {
      const entry = get(id);
      if (entry.host === host) return;
      if (entry.term.element === undefined) {
        entry.term.open(host);
      } else {
        host.appendChild(entry.term.element);
      }
      entry.host = host;
    },
    fit: (id) => {
      const entry = entries.get(id);
      if (entry?.host == null || entry.host.offsetParent === null) return null;
      entry.fit.fit();
      return { cols: entry.term.cols, rows: entry.term.rows };
    },
    focus: (id) => entries.get(id)?.term.focus(),
    setInput: (id, on) => {
      const { term } = get(id);
      term.options.disableStdin = !on;
      term.options.cursorBlink = on;
    },
  };
};
