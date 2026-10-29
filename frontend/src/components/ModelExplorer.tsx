import { memo, useEffect, useMemo, useRef, useState } from 'react';
import { KIND_GROUPS, kindGroup, kindLabel, type KindGroup, type ModelIndex } from '../model/ModelIndex';
import type { IRElement } from '../model/types';

interface Props {
  index: ModelIndex;
  selectedId: string | null;
  onSelect(id: string): void;
  onOpen(id: string): void;
  onOpenFile(file: string): void;
}

export function ElementIcon({ el }: { el: IRElement }) {
  const g = kindGroup(el.kind);
  const letter = g === 'other' ? el.kind[0] : g[0].toUpperCase();
  return (
    <span className={`icon g-${g} ${el.category === 'definition' ? 'def' : el.category === 'usage' ? 'usage' : ''}`} style={{ background: 'var(--gc)' }} aria-hidden>
      {letter}
    </span>
  );
}

export const ModelExplorer = memo(function ModelExplorer({ index, selectedId, onSelect, onOpen, onOpenFile }: Props) {
  const [query, setQuery] = useState('');
  const [kinds, setKinds] = useState<Set<KindGroup>>(new Set());
  const [open, setOpen] = useState<Set<string>>(() => new Set(index.roots.map((r) => r.id)));
  const selectedRow = useRef<HTMLDivElement>(null);

  const presentGroups = useMemo(() => {
    const counts = new Map<KindGroup, number>();
    for (const e of index.model.elements) counts.set(kindGroup(e.kind), (counts.get(kindGroup(e.kind)) ?? 0) + 1);
    return KIND_GROUPS.filter((g) => counts.has(g.key)).map((g) => ({ ...g, count: counts.get(g.key)! }));
  }, [index]);

  // elements visible under the current filter, with their ancestors
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q && !kinds.size) return null;
    const keep = new Set<string>();
    const direct = new Set<string>();
    for (const e of index.model.elements) {
      const nameHit = !q || (e.name ?? '').toLowerCase().includes(q) || (e.shortName ?? '').toLowerCase().includes(q) || (e.qualifiedName ?? '').toLowerCase().includes(q);
      const kindHit = !kinds.size || kinds.has(kindGroup(e.kind));
      if (nameHit && kindHit) {
        direct.add(e.id);
        keep.add(e.id);
        for (const a of index.ancestors(e.id)) keep.add(a.id);
      }
    }
    return { keep, direct };
  }, [index, query, kinds]);

  // reveal the selected element
  useEffect(() => {
    if (!selectedId || !index.get(selectedId)) return;
    const anc = index.ancestors(selectedId).map((a) => a.id);
    setOpen((o) => (anc.every((a) => o.has(a)) ? o : new Set([...o, ...anc])));
  }, [selectedId, index]);
  useEffect(() => {
    selectedRow.current?.scrollIntoView({ block: 'nearest' });
  }, [selectedId, open]);

  const toggle = (id: string) =>
    setOpen((o) => {
      const n = new Set(o);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });

  const renderNode = (el: IRElement, depth: number): React.ReactNode => {
    if (visible && !visible.keep.has(el.id)) return null;
    const kids = index.children(el.id);
    const isOpen = visible ? true : open.has(el.id);
    const dim = visible && !visible.direct.has(el.id);
    return (
      <li key={el.id}>
        <div
          ref={selectedId === el.id ? selectedRow : undefined}
          className={`tree-row${selectedId === el.id ? ' selected' : ''}${dim ? ' dim' : ''}`}
          style={{ paddingLeft: 6 + depth * 14 }}
          onClick={() => onSelect(el.id)}
          onDoubleClick={() => onOpen(el.id)}
          title={`${el.qualifiedName ?? el.id}\n${el.kind} — ${el.location.file}:${el.location.line}`}
          role="treeitem"
          aria-selected={selectedId === el.id}
          data-testid={`tree-${el.id}`}
        >
          <span
            className="caret"
            onClick={(e) => {
              e.stopPropagation();
              if (kids.length) toggle(el.id);
            }}
          >
            {kids.length ? (isOpen ? '▾' : '▸') : ''}
          </span>
          <ElementIcon el={el} />
          <span className="nm">{el.name ?? index.label(el.id)}</span>
          <span className="kd">{kindLabel(el)}</span>
        </div>
        {isOpen && kids.length > 0 && <ul className="tree">{kids.map((k) => renderNode(k, depth + 1))}</ul>}
      </li>
    );
  };

  return (
    <aside className="panel" aria-label="Model explorer">
      <div className="panel-head">Model Explorer</div>
      <div className="explorer-tools">
        <input placeholder="Filter by name…" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Filter elements by name" />
        <div className="chips" role="group" aria-label="Filter by element kind">
          {presentGroups.map((g) => (
            <button
              key={g.key}
              className={`chip${kinds.has(g.key) ? ' on' : ''}`}
              onClick={() =>
                setKinds((k) => {
                  const n = new Set(k);
                  if (n.has(g.key)) n.delete(g.key);
                  else n.add(g.key);
                  return n;
                })
              }
            >
              <span className={`dot g-${g.key}`} style={{ background: 'var(--gc)' }} />
              {g.label} {g.count}
            </button>
          ))}
          {(kinds.size > 0 || query) && (
            <button className="chip" onClick={() => { setKinds(new Set()); setQuery(''); }}>
              clear
            </button>
          )}
        </div>
      </div>
      <div className="panel-body">
        <ul className="tree" role="tree">
          {index.roots.map((r) => renderNode(r, 0))}
        </ul>
        {visible && visible.direct.size === 0 && <div className="empty">No matching elements.</div>}
      </div>
      <div className="files">
        <h4>Files ({index.model.files.length})</h4>
        {index.model.files.map((f) => (
          <div key={f.path} className="file-row" onClick={() => onOpenFile(f.path)} title="View source">
            <span className="dot" style={{ background: f.status === 'parsed' ? 'var(--ok)' : 'var(--error)' }} />
            <span className="mono">{f.path}</span>
            {!!f.syntaxErrors && <span className="count err">{f.syntaxErrors}</span>}
          </div>
        ))}
      </div>
    </aside>
  );
});
