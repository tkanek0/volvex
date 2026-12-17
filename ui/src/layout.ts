import { useSyncExternalStore } from "react";

/** Widths and visibility of the side panes, kept per browser. */
export type Layout = {
  leftWidth: number;
  rightWidth: number;
  leftOpen: boolean;
  rightOpen: boolean;
};

export type Side = "left" | "right";

/** Narrowest and widest a side pane may be dragged to. */
export const WIDTH_RANGE = [180, 640] as const;

const KEY = "volvex.layout.v1";
const DEFAULTS: Layout = { leftWidth: 240, rightWidth: 360, leftOpen: true, rightOpen: true };

const load = (): Layout => {
  try {
    return { ...DEFAULTS, ...(JSON.parse(localStorage.getItem(KEY) ?? "{}") as Partial<Layout>) };
  } catch {
    return DEFAULTS;
  }
};

let layout = load();
const listeners = new Set<() => void>();

const set = (patch: Partial<Layout>): void => {
  layout = { ...layout, ...patch };
  try {
    localStorage.setItem(KEY, JSON.stringify(layout));
  } catch {
    // The layout is a convenience; it may simply not persist.
  }
  listeners.forEach((listener) => listener());
};

/** React hook returning the side panes' layout. */
export const useLayout = (): Layout =>
  useSyncExternalStore(
    (listener) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    () => layout,
  );

/** Set a side pane's width, kept within WIDTH_RANGE. */
export const setWidth = (side: Side, width: number): void => {
  const clamped = Math.round(Math.min(WIDTH_RANGE[1], Math.max(WIDTH_RANGE[0], width)));
  set(side === "left" ? { leftWidth: clamped } : { rightWidth: clamped });
};

/** Show or hide a side pane. */
export const toggleSide = (side: Side): void =>
  set(side === "left" ? { leftOpen: !layout.leftOpen } : { rightOpen: !layout.rightOpen });
