import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { comboOf, display } from "./keys";

const HINT_WIDTH = 280;

/** A label whose explanation pops up while the pointer is over it. */
export const HintLabel = ({ text, hint }: { text: string; hint: string }) => {
  const ref = useRef<HTMLSpanElement>(null);
  const [at, setAt] = useState<{ left: number; top: number } | null>(null);
  const show = (): void => {
    const rect = ref.current?.getBoundingClientRect();
    if (rect === undefined) return;
    // Fixed to the window and rendered in <body>, so no scrolling, clipping or scaled
    // ancestor moves or hides it; kept inside the window.
    setAt({ left: Math.min(rect.left, window.innerWidth - HINT_WIDTH - 8), top: rect.bottom + 4 });
  };
  return (
    <span ref={ref} className="hint-label" onMouseEnter={show} onMouseLeave={() => setAt(null)}>
      {text}
      {at !== null &&
        createPortal(
          <span className="hint-popup" style={{ ...at, maxWidth: HINT_WIDTH }}>
            {hint}
          </span>,
          document.body,
        )}
    </span>
  );
};

/** A labelled input. */
export const Field = ({
  label,
  hint,
  children,
}: {
  label: string;
  hint: string;
  children: ReactNode;
}) => (
  <label className="field">
    <HintLabel text={label} hint={hint} />
    {children}
  </label>
);

/** A labelled checkbox. */
export const Check = ({
  label,
  hint,
  checked,
  onChange,
}: {
  label: string;
  hint: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) => (
  <label className="check">
    <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
    <HintLabel text={label} hint={hint} />
  </label>
);

/** A device picker that keeps a configured name visible even if no device matches it. */
export const DeviceSelect = ({
  value,
  options,
  onChange,
  empty = "(system default)",
}: {
  value: string;
  options: string[];
  onChange: (value: string) => void;
  empty?: string;
}) => {
  const all = value !== "" && !options.includes(value) ? [value, ...options] : options;
  return (
    <select value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{empty}</option>
      {all.map((name) => (
        <option key={name} value={name}>
          {name}
        </option>
      ))}
    </select>
  );
};

/** A number input that commits on blur or Enter, so half-typed values are never saved. */
export const NumberField = ({
  value,
  min,
  max,
  step,
  onCommit,
}: {
  value: number;
  min: number;
  max: number;
  step: number;
  onCommit: (value: number) => void;
}) => {
  const [text, setText] = useState(String(value));
  useEffect(() => setText(String(value)), [value]);
  const commit = (): void => {
    const parsed = Number(text);
    if (text.trim() === "" || !Number.isFinite(parsed)) {
      setText(String(value));
      return;
    }
    const clamped = Math.min(max, Math.max(min, parsed));
    setText(String(clamped));
    if (clamped !== value) onCommit(clamped);
  };
  return (
    <input
      type="number"
      min={min}
      max={max}
      step={step}
      value={text}
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === "Enter") commit();
      }}
    />
  );
};

/** One word per row with a remove button, and an input to add more. */
export const WordList = ({ words, onChange }: { words: string[]; onChange: (words: string[]) => void }) => {
  const [draft, setDraft] = useState("");
  const add = (): void => {
    const word = draft.trim();
    setDraft("");
    if (word !== "" && !words.some((w) => w.toLowerCase() === word.toLowerCase())) {
      onChange([...words, word]);
    }
  };
  return (
    <div className="word-list">
      <div className="word-rows">
        {words.map((word) => (
          <div key={word} className="word-row">
            <span>{word}</span>
            <button className="icon" title="Remove" onClick={() => onChange(words.filter((w) => w !== word))}>
              ×
            </button>
          </div>
        ))}
        {words.length === 0 && <div className="empty">No keywords.</div>}
      </div>
      <div className="word-add">
        <input
          value={draft}
          placeholder="Add a keyword"
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") add();
          }}
        />
        <button disabled={draft.trim() === ""} onClick={add}>
          Add
        </button>
      </div>
    </div>
  );
};

/** A field that records the next key combination pressed in it (Escape cancels). */
export const KeyCapture = ({ value, onCommit }: { value: string; onCommit: (spec: string) => void }) => {
  const [waiting, setWaiting] = useState(false);
  return (
    <button
      className="key-capture"
      onClick={() => setWaiting(true)}
      onBlur={() => setWaiting(false)}
      onKeyDown={(e) => {
        if (!waiting) return;
        e.preventDefault();
        e.stopPropagation(); // keep Escape from closing the dialog
        if (e.key === "Escape") {
          setWaiting(false);
          return;
        }
        const combo = comboOf(e.nativeEvent);
        if (combo === null) return;
        setWaiting(false);
        if (combo !== value) onCommit(combo);
      }}
    >
      {waiting ? "Press keys…" : value ? display(value) : "(none)"}
    </button>
  );
};
