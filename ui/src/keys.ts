/**
 * Window shortcuts written like "Mod+Enter": modifiers joined by "+", then a key
 * (KeyboardEvent.key, single letters lower-case). "Mod" is Cmd on macOS, Ctrl elsewhere.
 */

const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform);
const MODIFIERS = ["Mod", "Ctrl", "Alt", "Shift", "Meta"] as const;

let bound: string[] = [];

const normalizeKey = (key: string): string => (key.length === 1 ? key.toLowerCase() : key);

const canonical = (spec: string): string => {
  const parts = spec.split("+").map((p) => p.trim()).filter(Boolean);
  const key = normalizeKey(parts.pop() ?? "");
  const mods = MODIFIERS.filter((m) => parts.some((p) => p.toLowerCase() === m.toLowerCase()));
  return [...mods, key].join("+");
};

/** The combo a key event stands for, or null for a lone modifier key. */
export const comboOf = (e: KeyboardEvent): string | null => {
  if (["Control", "Alt", "Shift", "Meta"].includes(e.key)) return null;
  const mods = [
    (IS_MAC ? e.metaKey : e.ctrlKey) && "Mod",
    IS_MAC && e.ctrlKey && "Ctrl",
    !IS_MAC && e.metaKey && "Meta",
    e.altKey && "Alt",
    e.shiftKey && "Shift",
  ].filter((m): m is string => typeof m === "string");
  return canonical([...mods, e.key].join("+"));
};

/** Whether a key event matches a shortcut spec. */
export const matches = (e: KeyboardEvent, spec: string): boolean =>
  spec !== "" && comboOf(e) === canonical(spec);

/** Shortcut spec as shown to the user, e.g. "Ctrl+Enter" or "⌘+Enter". */
export const display = (spec: string): string =>
  canonical(spec).replace("Mod", IS_MAC ? "⌘" : "Ctrl");

/** Set the shortcuts the terminals must leave to the window. */
export const setBound = (specs: string[]): void => {
  bound = specs;
};

/** Whether a key event is one of the window's shortcuts. */
export const isBound = (e: KeyboardEvent): boolean => bound.some((spec) => matches(e, spec));
