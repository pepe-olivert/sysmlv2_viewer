import { useEffect, useRef, useState } from 'react';
import { fetchSource } from '../model/api';
import type { SourceLocation } from '../model/types';

interface Props {
  loc: SourceLocation;
  onClose(): void;
  onCopy(text: string): void;
}

/** Read-only view of a model file served by the backend (only discovered model files are served). */
export function SourceViewer({ loc, onClose, onCopy }: Props) {
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const hl = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let current = true; // the text of a file asked for earlier never replaces the one shown now
    setText(null);
    setError(null);
    fetchSource(loc.file).then((t) => current && setText(t), (e: unknown) => current && setError(String(e)));
    return () => {
      current = false;
    };
  }, [loc.file]);
  useEffect(() => {
    hl.current?.scrollIntoView({ block: 'center' });
  }, [text, loc.line]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  const ref = `${loc.file}:${loc.line}:${loc.column}`;
  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label={`Source ${ref}`}>
        <div className="modal-head">
          <b className="mono">{ref}</b>
          <button className="btn small" onClick={() => onCopy(ref)}>Copy location</button>
          <span className="spacer" />
          <button className="btn small" onClick={onClose}>Close (Esc)</button>
        </div>
        <div className="code">
          {error && <div className="empty">{error}</div>}
          {text === null && !error && <div className="empty">Loading…</div>}
          {text?.split('\n').map((line, i) => {
            const n = i + 1;
            const inRange = n >= loc.line && n <= (loc.endLine || loc.line);
            return (
              <div key={n} className={`ln${inRange ? ' hl' : ''}`} ref={n === loc.line ? hl : undefined}>
                <span>{n}</span>
                <pre>{line || ' '}</pre>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
