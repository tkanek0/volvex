import type { PointerEvent } from "react";
import { setWidth, toggleSide, useLayout } from "./layout";
import type { Side } from "./layout";

/** Handle on a side pane's inner border; dragging it changes that pane's width. */
export const SideResizer = ({ side }: { side: Side }) => {
  const layout = useLayout();
  const onPointerDown = (e: PointerEvent<HTMLDivElement>): void => {
    e.preventDefault();
    const handle = e.currentTarget;
    handle.setPointerCapture(e.pointerId); // keeps the moves while over the terminal
    const start = e.clientX;
    const width = side === "left" ? layout.leftWidth : layout.rightWidth;
    handle.onpointermove = (ev) => setWidth(side, width + (side === "left" ? ev.clientX - start : start - ev.clientX));
    handle.onpointerup = () => {
      handle.onpointermove = null;
      handle.onpointerup = null;
    };
  };
  return <div className="side-resizer" onPointerDown={onPointerDown} />;
};

const PANE_ICON: Record<Side, string> = { left: "M9 4v16", right: "M15 4v16" };

/** Top bar button that shows or hides a side pane. */
export const SideToggle = ({ side, label }: { side: Side; label: string }) => {
  const layout = useLayout();
  const open = side === "left" ? layout.leftOpen : layout.rightOpen;
  return (
    <button
      className={`side-toggle ${open ? "on" : ""}`}
      title={`${open ? "Hide" : "Show"} ${label}`}
      aria-label={`Toggle ${label}`}
      onClick={() => toggleSide(side)}
    >
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <rect x="3" y="4" width="18" height="16" rx="2" />
        <path d={PANE_ICON[side]} />
      </svg>
    </button>
  );
};
