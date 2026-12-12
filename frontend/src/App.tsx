import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { DiagramCanvas, type CanvasHandle } from './components/DiagramCanvas';
import { DiagnosticsPanel, pilotLabel } from './components/DiagnosticsPanel';
import { Inspector } from './components/Inspector';
import { ModelExplorer } from './components/ModelExplorer';
import { RequirementsTable } from './components/RequirementsTable';
import { SourceViewer } from './components/SourceViewer';
import { buildBehavior } from './diagrams/behavior';
import { buildConnections, connectionContexts } from './diagrams/connections';
import { buildPackages } from './diagrams/packages';
import { buildRequirements, isRequirement } from './diagrams/requirements';
import { buildStructure, defaultStructureRoot, partChildren } from './diagrams/structure';
import type { DiagramGraph, Direction } from './diagrams/types';
import { buildView, viewUsages } from './diagrams/views';
import { useModel } from './hooks/useModel';
import { usePilot } from './hooks/usePilot';
import { fetchModel, fetchPilot } from './model/api';
import { kindGroup, type ModelIndex } from './model/ModelIndex';
import { viewDetails, type IRModel, type PilotState, type SourceLocation } from './model/types';

export type View = 'structure' | 'connections' | 'requirements' | 'behavior' | 'packages' | 'views';

const VIEWS: { key: View; label: string }[] = [
  { key: 'structure', label: 'Structure' },
  { key: 'connections', label: 'Connections' },
  { key: 'requirements', label: 'Requirements' },
  { key: 'behavior', label: 'Behavior' },
  { key: 'packages', label: 'Packages' },
  { key: 'views', label: 'Views' },
];

const DEFAULT_DIRECTION: Record<View, Direction> = {
  structure: 'RIGHT',
  connections: 'RIGHT',
  requirements: 'DOWN',
  behavior: 'RIGHT',
  packages: 'DOWN',
  views: 'RIGHT',
};

/** Which view best shows an element, and how to focus it there. */
function viewFor(index: ModelIndex, id: string): View {
  const el = index.get(id);
  if (!el) return 'structure';
  const g = kindGroup(el.kind);
  if (g === 'package') return 'packages';
  if (el.kind === 'ViewUsage' && viewDetails(el)) return 'views';
  if (isRequirement(el) || g === 'requirement') return 'requirements';
  if (g === 'action' || g === 'state') return 'behavior';
  if (g === 'connection' || g === 'interface') return 'connections';
  return 'structure';
}

interface AppProps {
  loader?: (refresh: boolean) => Promise<IRModel>;
  /** official Pilot validation of the model (GET /api/validation/pilot) */
  pilotLoader?: (refresh: boolean) => Promise<PilotState>;
}

export default function App({ loader = fetchModel, pilotLoader = fetchPilot }: AppProps) {
  const { model, index, loading, error, reload } = useModel(loader);
  const pilot = usePilot(pilotLoader, model);
  const [view, setView] = useState<View>('structure');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [highlightRelated, setHighlightRelated] = useState(true);
  const [showDiagnostics, setShowDiagnostics] = useState(false);
  const [sourceLoc, setSourceLoc] = useState<SourceLocation | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [directions, setDirections] = useState(DEFAULT_DIRECTION);
  const canvas = useRef<CanvasHandle>(null);
  const pendingFocus = useRef<string | null>(null);
  // per-view state
  const [structRoot, setStructRoot] = useState<string | null>(null);
  const [structHistory, setStructHistory] = useState<string[]>([]);
  const [structMode, setStructMode] = useState<'usage' | 'definition'>('usage');
  const [expandState, setExpandState] = useState<Record<string, boolean>>({});
  const [showAttributes, setShowAttributes] = useState(true);
  const [showPorts, setShowPorts] = useState(false);
  const [showDefinitions, setShowDefinitions] = useState(false);
  const [connContext, setConnContext] = useState<string | null>(null);
  const [reqMode, setReqMode] = useState<'graph' | 'table'>('graph');
  const [reqGroup, setReqGroup] = useState(false);
  const [pkgRefs, setPkgRefs] = useState(true);
  const [viewId, setViewId] = useState<string | null>(null);

  const notify = useCallback((msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(null), 2200);
  }, []);

  // keep selections valid across reloads (IDs are stable)
  useEffect(() => {
    if (!index) return;
    if (!structRoot || !index.get(structRoot)) setStructRoot(defaultStructureRoot(index) ?? null);
    const ctxs = connectionContexts(index);
    if (!connContext || !ctxs.includes(connContext)) setConnContext(ctxs[0] ?? null);
    if (!viewId || !viewDetails(index.get(viewId))) setViewId(viewUsages(index)[0]?.id ?? null);
    if (selectedId && !selectedId.startsWith('rel:') && !index.get(selectedId)) setSelectedId(null);
    if (index.model.summary.parseErrors > 0) setShowDiagnostics(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [index]);

  const contexts = useMemo(() => (index ? connectionContexts(index) : []), [index]);
  const structureRoots = useMemo(() => (index ? index.structureRoots() : []), [index]);
  const views = useMemo(() => (index ? viewUsages(index) : []), [index]);

  const graph: DiagramGraph | null = useMemo(() => {
    if (!index) return null;
    const direction = directions[view];
    switch (view) {
      case 'structure':
        return structRoot
          ? buildStructure(index, { rootId: structRoot, mode: structMode, expandState, defaultDepth: 1, showAttributes, showPorts, showDefinitions, direction })
          : { nodes: [], edges: [], notices: ['The model has no part definitions or usages.'], direction };
      case 'connections':
        return connContext
          ? buildConnections(index, connContext, direction)
          : { nodes: [], edges: [], notices: ['No element in the model owns or inherits connectors.'], direction };
      case 'requirements':
        return reqMode === 'graph' ? buildRequirements(index, { groupByPackage: reqGroup, direction }) : null;
      case 'behavior':
        return buildBehavior(index, direction);
      case 'packages':
        return buildPackages(index, { showReferences: pkgRefs, direction });
      case 'views':
        return viewId
          ? buildView(index, viewId, direction)
          : { nodes: [], edges: [], notices: ['The model has no views (view usages).'], direction };
    }
  }, [index, view, directions, structRoot, structMode, expandState, showAttributes, showPorts, showDefinitions, connContext, reqMode, reqGroup, pkgRefs, viewId]);

  const relatedRelIds = useMemo(() => {
    if (!index || !selectedId) return new Set<string>();
    if (selectedId.startsWith('rel:')) return new Set([selectedId.slice(4)]);
    return new Set(index.related(selectedId).map((r) => r.id));
  }, [index, selectedId]);

  const select = useCallback((id: string | null, focus = false) => {
    setSelectedId(id);
    if (focus && id) canvas.current?.focus(id);
  }, []);

  /** Navigate: show the element in the most suitable view (double-click / "open"). */
  const open = useCallback(
    (id: string) => {
      if (!index) return;
      const el = index.get(id);
      if (!el) return;
      setSelectedId(id);
      if (view === 'structure' && (kindGroup(el.kind) === 'part') && (partChildren(index, id).length || el.category === 'definition')) {
        if (structRoot && structRoot !== id) setStructHistory((h) => [...h, structRoot]);
        setStructRoot(id);
        return;
      }
      if (view === 'connections' && contexts.includes(id)) {
        setConnContext(id);
        return;
      }
      const target = viewFor(index, id);
      if (target === 'views') {
        setViewId(id);
        setView('views');
        return;
      }
      if (target === 'structure' && kindGroup(el.kind) === 'part' && el.category !== 'relationship') {
        if (structRoot && structRoot !== id) setStructHistory((h) => [...h, structRoot]);
        setStructRoot(id);
      }
      if (target === 'connections' && el.owner && contexts.includes(el.owner)) setConnContext(el.owner);
      if (target === 'requirements') setReqMode('graph');
      pendingFocus.current = id;
      setView(target);
    },
    [index, view, structRoot, contexts],
  );

  const onToggle = useCallback((nodeId: string, expanded: boolean) => {
    setExpandState((s) => ({ ...s, [nodeId]: !expanded }));
  }, []);

  const doReload = async () => {
    const m = await reload(true);
    if (m) notify(`Model reloaded: ${m.summary.filesParsed} files, ${m.summary.elements} elements`);
  };

  // a diagram node stays selected only while it shows the selected element
  useEffect(() => {
    if (selectedNodeId && selectedNodeId !== selectedId && !selectedNodeId.endsWith(`/${selectedId}`)) setSelectedNodeId(null);
  }, [selectedId, selectedNodeId]);

  const onSearchEnter = () => {
    if (!index) return;
    const hit = index.search(search)[0];
    if (!hit) return notify(`No element matches "${search}"`);
    setSelectedId(hit.id);
    if (!canvas.current?.focus(hit.id)) notify(`${hit.name} is not in this diagram — double-click it in the explorer to open it`);
  };

  const copy = useCallback(
    (text: string) => {
      navigator.clipboard?.writeText(text).then(
        () => notify(`Copied ${text}`),
        () => notify(text),
      );
    },
    [notify],
  );

  if (error && !model) {
    return (
      <div className="error-screen">
        <h2>Cannot load the SysML v2 model</h2>
        <pre>{error}</pre>
        <p>
          Start the application with <code>docker compose up -d</code> (or the backend with <code>python -m sysml_ir serve</code> from <code>backend/</code>) and reload this page.
        </p>
        <button className="btn primary" onClick={() => reload(true)}>Retry</button>
      </div>
    );
  }
  if (!model || !index) return <div className="empty">Loading model…</div>;

  const s = model.summary;
  const errors = model.diagnostics.filter((d) => d.severity === 'error').length;
  const warnings = model.diagnostics.filter((d) => d.severity === 'warning').length;
  const tableMode = view === 'requirements' && reqMode === 'table';
  const noDiagram = tableMode;

  return (
    <div className="app">
      <header className="toolbar">
        <div className="brand">
          <b>SysML v2 Viewer</b>
          <span title={model.model.name}>{model.model.name}</span>
        </div>
        <nav className="tabs" aria-label="Diagram selector">
          {VIEWS.map((v) => (
            <button key={v.key} className={view === v.key ? 'active' : ''} onClick={() => setView(v.key)}>
              {v.label}
            </button>
          ))}
        </nav>
        <div className="tb-group">
          <input
            type="search"
            placeholder="Search…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && onSearchEnter()}
            aria-label="Search elements"
            style={{ width: 150 }}
          />
        </div>
        <div className="tb-sep" />
        <div className="tb-group">
          <button
            className="btn"
            disabled={noDiagram}
            onClick={() => setDirections((d) => ({ ...d, [view]: d[view] === 'RIGHT' ? 'DOWN' : 'RIGHT' }))}
            title="Toggle layout direction"
          >
            {directions[view] === 'RIGHT' ? '→ L-R' : '↓ T-B'}
          </button>
          <button className="btn" disabled={noDiagram} onClick={() => canvas.current?.relayout()} title="Re-run automatic layout">
            Auto-layout
          </button>
          <button className="btn" disabled={noDiagram} onClick={() => canvas.current?.fit()} title="Fit diagram to view">
            Fit
          </button>
          <button className={`btn${highlightRelated ? ' on' : ''}`} onClick={() => setHighlightRelated((h) => !h)} title="Dim elements unrelated to the selection">
            Related
          </button>
        </div>
        <div className="tb-sep" />
        <div className="tb-group">
          <button className="btn" disabled={noDiagram} onClick={() => canvas.current?.exportImage('svg', `${model.model.rootDirectory}-${view}`)}>
            SVG
          </button>
          <button className="btn" disabled={noDiagram} onClick={() => canvas.current?.exportImage('png', `${model.model.rootDirectory}-${view}`)}>
            PNG
          </button>
        </div>
        <span className="spacer" />
        <button className={`btn${showDiagnostics ? ' on' : ''}`} onClick={() => setShowDiagnostics((d) => !d)} title="Diagnostics: ANTLR parser, viewer extraction and official Pilot validation">
          Diagnostics{' '}{errors > 0 && <span className="count err">{errors}</span>}
          {warnings > 0 && <span className="count warn">{warnings}</span>}
          <span className="pilot-badge" data-testid="pilot-badge" title="Official validation with the SysML v2 Pilot Implementation">
            Pilot <span className={`sev ${pilotLabel(pilot).cls}`}>{pilotLabel(pilot).text}</span>
          </span>
        </button>
        <button className="btn primary" onClick={doReload} disabled={loading} title="Re-parse the .sysml files and reload">
          {loading ? 'Reloading…' : '⟳ Reload model'}
        </button>
      </header>

      <div className="workspace">
        <ModelExplorer
          index={index}
          selectedId={selectedId?.startsWith('rel:') ? null : selectedId}
          onSelect={(id) => select(id, true)}
          onOpen={open}
          onOpenFile={(file) => setSourceLoc({ file, line: 1, column: 1, endLine: 1, endColumn: 1 })}
        />

        <main className="canvas-wrap" aria-label="Diagram canvas">
          <div className="canvas-bar">
            {view === 'structure' && (
              <>
                {structHistory.length > 0 && (
                  <button className="btn small" onClick={() => { setStructRoot(structHistory[structHistory.length - 1]); setStructHistory((h) => h.slice(0, -1)); }}>
                    ← Back
                  </button>
                )}
                <label>
                  Root
                  <select value={structRoot ?? ''} onChange={(e) => { setStructHistory((h) => (structRoot ? [...h, structRoot] : h)); setStructRoot(e.target.value); }} aria-label="Structure root">
                    {structureRoots.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name} {r.category === 'usage' ? `: ${index.typeLabel(r.id) ?? ''} (usage)` : '(part def)'}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="tabs">
                  <button className={structMode === 'usage' ? 'active' : ''} onClick={() => setStructMode('usage')}>Decomposition</button>
                  <button className={structMode === 'definition' ? 'active' : ''} onClick={() => setStructMode('definition')}>Definitions</button>
                </div>
                <label><input type="checkbox" checked={showAttributes} onChange={(e) => setShowAttributes(e.target.checked)} /> attributes</label>
                <label><input type="checkbox" checked={showPorts} onChange={(e) => setShowPorts(e.target.checked)} /> ports</label>
                {structMode === 'usage' && (
                  <>
                    <label><input type="checkbox" checked={showDefinitions} onChange={(e) => setShowDefinitions(e.target.checked)} /> definitions</label>
                    <button className="btn small" onClick={() => setExpandState(expandAll(index, structRoot))}>Expand all</button>
                    <button className="btn small" onClick={() => setExpandState(collapseAll(graph))}>Collapse all</button>
                  </>
                )}
                <span style={{ color: 'var(--text-3)', fontSize: 11 }}>Double-click a part to make it the root.</span>
              </>
            )}
            {view === 'connections' && (
              <label>
                Context
                <select value={connContext ?? ''} onChange={(e) => setConnContext(e.target.value)} aria-label="Connection context">
                  {contexts.map((c) => (
                    <option key={c} value={c}>
                      {index.get(c)?.qualifiedName ?? c} {index.get(c)?.category === 'usage' ? '(usage)' : '(definition)'}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {view === 'requirements' && (
              <>
                <div className="tabs">
                  <button className={reqMode === 'graph' ? 'active' : ''} onClick={() => setReqMode('graph')}>Diagram</button>
                  <button className={reqMode === 'table' ? 'active' : ''} onClick={() => setReqMode('table')}>Table</button>
                </div>
                {reqMode === 'graph' && <label><input type="checkbox" checked={reqGroup} onChange={(e) => setReqGroup(e.target.checked)} /> group by package</label>}
              </>
            )}
            {view === 'packages' && (
              <label><input type="checkbox" checked={pkgRefs} onChange={(e) => setPkgRefs(e.target.checked)} /> show resolved cross-package references</label>
            )}
            {view === 'views' && (
              <>
                <label>
                  View
                  <select value={viewId ?? ''} onChange={(e) => setViewId(e.target.value)} aria-label="View">
                    {views.map((v) => (
                      <option key={v.id} value={v.id}>{v.qualifiedName ?? v.id}</option>
                    ))}
                  </select>
                </label>
                {viewId && <ViewSummary index={index} viewId={viewId} />}
              </>
            )}
            {view === 'behavior' && <span style={{ color: 'var(--text-3)', fontSize: 12 }}>Actions, states and their explicitly modeled transitions / successions.</span>}
            <span className="spacer" />
            <span style={{ color: 'var(--text-3)', fontSize: 11 }}>
              {s.filesParsed}/{s.filesDiscovered} files · {s.elements} elements · {s.relationshipsResolved}/{s.relationships} relationships resolved
            </span>
          </div>
          {tableMode ? (
            <div className="canvas">
              <RequirementsTable index={index} selectedId={selectedId} onSelect={(id) => setSelectedId(id)} />
            </div>
          ) : (
            <DiagramCanvas
              ref={canvas}
              graph={graph}
              selectedId={selectedId}
              selectedNodeId={selectedNodeId}
              relatedRelIds={relatedRelIds}
              highlightRelated={highlightRelated}
              searchQuery={search}
              onSelect={(id, nodeId) => {
                setSelectedId(id);
                setSelectedNodeId(nodeId ?? null);
              }}
              onOpen={open}
              onToggle={onToggle}
              onLayoutDone={() => {
                const f = pendingFocus.current;
                pendingFocus.current = null;
                if (f) window.setTimeout(() => canvas.current?.focus(f), 260);
              }}
            />
          )}
        </main>

        <Inspector
          index={index}
          selectedId={selectedId}
          onSelect={(id) => select(id, true)}
          onShowSource={setSourceLoc}
          onCopy={copy}
        />
      </div>

      {showDiagnostics && <DiagnosticsPanel index={index} pilot={pilot} onSelect={(id) => select(id, true)} onShowSource={setSourceLoc} onClose={() => setShowDiagnostics(false)} />}
      {sourceLoc && <SourceViewer loc={sourceLoc} onClose={() => setSourceLoc(null)} onCopy={copy} />}
      {toast && <div className="toast" role="status">{toast}</div>}
    </div>
  );
}

function expandAll(index: ModelIndex, rootId: string | null): Record<string, boolean> {
  const out: Record<string, boolean> = {};
  if (!rootId) return out;
  const walk = (id: string, nodeId: string, trail: string[]) => {
    const kids = partChildren(index, id);
    if (!kids.length) return;
    out[nodeId] = true;
    for (const k of kids) if (!trail.includes(k.el.id)) walk(k.el.id, `${nodeId}/${k.el.id}`, [...trail, k.el.id]);
  };
  walk(rootId, rootId, [rootId]);
  return out;
}

function collapseAll(graph: DiagramGraph | null): Record<string, boolean> {
  const out: Record<string, boolean> = {};
  for (const n of graph?.nodes ?? []) if (n.expandable) out[n.id] = false;
  return out;
}

function ViewSummary({ index, viewId }: { index: ModelIndex; viewId: string }) {
  const v = viewDetails(index.get(viewId));
  if (!v) return null;
  const exposes = v.exposes.map((id) => String(index.relById.get(id)?.attributes?.text ?? '')).filter(Boolean);
  const parts = [
    ...exposes,
    v.rendering ? `render ${v.rendering.split('::').pop()}` : null,
    ...v.filters.map((f) => `filter ${f.text}${f.supported ? '' : ' (not applied)'}`),
  ].filter(Boolean);
  return (
    <span style={{ color: 'var(--text-3)', fontSize: 12 }} data-testid="view-summary">
      {parts.join(' · ')} — {v.members.length} element(s)
    </span>
  );
}
