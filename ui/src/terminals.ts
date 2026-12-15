import { FitAddon } from "@xterm/addon-fit";
import { Terminal } from "@xterm/xterm";
import type { Connection } from "./api";

/** Key that asks the active agent to respond; xterm must not swallow it. */
export const ASK_KEY = "F8";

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
  dispose: (id: string) => void;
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
        theme: { background: "#16171a", foreground: "#d6d7db" },
      });
      const fit = new FitAddon();
      term.loadAddon(fit);
      term.attachCustomKeyEventHandler((e) => e.key !== ASK_KEY);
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
    dispose: (id) => {
      entries.get(id)?.term.dispose();
      entries.delete(id);
    },
  };
};
