import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState } from 'react';
import {
  Background,
  BackgroundVariant,
  ConnectionMode,
  Controls,
  MiniMap,
  ReactFlow,
  applyNodeChanges,
  getNodesBounds,
  getViewportForBounds,
  useReactFlow,
  type Edge,
  type Node,
  type NodeChange,
} from '@xyflow/react';
import { toPng, toSvg } from 'html-to-image';
import type { DiagramGraph, EdgeKind } from '../diagrams/types';
import { EDGE_LEGEND } from '../diagrams/types';
import { isLargeDiagram, layoutDiagram, type ElementNodeData, type RoutedEdgeData } from '../layouts/elk';
import { DiagramActionsContext } from './nodes/DiagramContext';
import { nodeTypes } from './nodes/ElementNode';
import { edgeTypes, MARKERS, markerShape } from './RoutedEdge';

export interface CanvasHandle {
  fit(): void;
  relayout(): void;
  exportImage(format: 'png' | 'svg', fileName: string): Promise<void>;
  /** frame a diagram node (by node id) or every node of an element (by element id) */
  focus(id: string): boolean;
}

interface Props {
  graph: DiagramGraph | null;
  selectedId: string | null;
  /** a concrete diagram node of the selected element (one occurrence of a repeated feature); highlighted alone */
  selectedNodeId?: string | null;
  /** relationship ids touching the selection (element or relationship) */
  relatedRelIds: Set<string>;
  highlightRelated: boolean;
  searchQuery: string;
  onSelect(elementId: string | null, nodeId?: string | null): void;
  onOpen(elementId: string): void;
  onToggle(nodeId: string, expanded: boolean): void;
  onLayoutDone?(nodeCount: number): void;
}

type RFNode = Node<ElementNodeData & { hl?: string }>;
type RFEdge = Edge<RoutedEdgeData & { free?: boolean; hl?: 'hl' | 'dim' }>;

export const DiagramCanvas = forwardRef<CanvasHandle, Props>(function DiagramCanvas(props, ref) {
  const { graph, selectedId, selectedNodeId, relatedRelIds, highlightRelated, searchQuery, onSelect, onOpen, onToggle, onLayoutDone } = props;
  const rf = useReactFlow();
  const [nodes, setNodes] = useState<RFNode[]>([]);
  const [edges, setEdges] = useState<RFEdge[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [skipped, setSkipped] = useState<string[]>([]);
  const [moved, setMoved] = useState<Set<string>>(new Set());
  const [layoutTick, setLayoutTick] = useState(0);
  const [hideNotices, setHideNotices] = useState(false);
  const fitPending = useRef(false);
  const viewMoved = useRef(false); // the person zoomed or panned since the last layout
  const wrapper = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    if (!graph) {
      setNodes([]);
      setEdges([]);
      return;
    }
    setBusy(true);
    setError(null);
    setHideNotices(false);
    layoutDiagram(graph)
      .then((res) => {
        if (cancelled) return;
        setNodes(res.nodes as RFNode[]);
        setEdges(res.edges as RFEdge[]);
        if (res.skippedEdges.length) console.warn('Edges without a node at one end were not drawn', res.skippedEdges);
        setSkipped(res.skippedEdges.map((e) => `${e.kind} ${e.source} → ${e.target}`));
        setMoved(new Set());
        fitPending.current = true;
        viewMoved.current = false;
        onLayoutDone?.(res.nodes.length);
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        // Explicit error state: the previous view's diagram must not stay on screen as if it belonged to this graph.
        // The exception is reported (console and banner), not swallowed.
        console.error('Diagram layout failed', err);
        setNodes([]);
        setEdges([]);
        setMoved(new Set());
        setSkipped([]);
        setError(String(err));
      })
      .finally(() => !cancelled && setBusy(false));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [graph, layoutTick]);

  useEffect(() => {
    if (fitPending.current && nodes.length) {
      fitPending.current = false;
      requestAnimationFrame(() => rf.fitView({ padding: 0.12, duration: 200, maxZoom: 1.2 }));
    }
  }, [nodes, rf]);

  // the area got another size (a panel was opened, closed or resized, or the window changed): keep the whole diagram in
  // it, unless the person zoomed, panned or focused an element since the last layout
  useEffect(() => {
    const el = wrapper.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    let size = '';
    let timer = 0;
    const ro = new ResizeObserver(() => {
      const now = `${el.clientWidth}x${el.clientHeight}`;
      const first = !size;
      if (now === size) return;
      size = now;
      if (first) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => !viewMoved.current && rf.fitView({ padding: 0.12, maxZoom: 1.2 }), 120);
    });
    ro.observe(el);
    return () => {
      window.clearTimeout(timer);
      ro.disconnect();
    };
  }, [rf]);

  const parentOf = useMemo(() => new Map(nodes.map((n) => [n.id, n.parentId])), [nodes]);
  const isMoved = useCallback(
    (id: string) => {
      let cur: string | undefined = id;
      while (cur) {
        if (moved.has(cur)) return true;
        cur = parentOf.get(cur);
      }
      return false;
    },
    [moved, parentOf],
  );

  // selection / search highlighting without re-layout
  const { viewNodes, viewEdges } = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const exact = selectedNodeId && nodes.find((n) => n.id === selectedNodeId && n.data.d.elementId === selectedId);
    const selNodes = new Set(exact ? [exact.id] : nodes.filter((n) => selectedId && n.data.d.elementId === selectedId).map((n) => n.id));
    const relEdges = new Set<string>();
    const relNodes = new Set<string>();
    if (selectedId) {
      for (const e of edges) {
        const rels = e.data?.d.relationshipIds ?? [];
        if (selNodes.has(e.source) || selNodes.has(e.target) || rels.some((r) => relatedRelIds.has(r))) {
          relEdges.add(e.id);
          relNodes.add(e.source);
          relNodes.add(e.target);
        }
      }
    }
    const dimOthers = highlightRelated && (selNodes.size > 0 || relEdges.size > 0);
    const viewNodes = nodes.map((n) => {
      let hl: string | undefined;
      if (selNodes.has(n.id)) hl = 'selected';
      else if (relNodes.has(n.id) && highlightRelated) hl = 'related';
      else if (q && (n.data.d.title.toLowerCase().includes(q) || (n.data.d.elementId ?? '').toLowerCase().includes(q))) hl = 'match';
      else if (dimOthers && !n.data.d.isGroup) hl = 'dim';
      return hl === n.data.hl ? n : { ...n, data: { ...n.data, hl } };
    });
    const viewEdges = edges.map((e) => {
      const hl: 'hl' | 'dim' | undefined = relEdges.has(e.id) ? 'hl' : dimOthers ? 'dim' : undefined;
      const free = isMoved(e.source) || isMoved(e.target);
      return { ...e, data: { ...e.data!, hl, free } };
    });
    return { viewNodes, viewEdges };
  }, [nodes, edges, selectedId, selectedNodeId, relatedRelIds, highlightRelated, searchQuery, isMoved]);

  const onNodesChange = useCallback((changes: NodeChange<RFNode>[]) => {
    const dragged = changes.filter((c) => c.type === 'position' && c.dragging).map((c) => (c as { id: string }).id);
    if (dragged.length) setMoved((m) => (dragged.every((d) => m.has(d)) ? m : new Set([...m, ...dragged])));
    setNodes((ns) => applyNodeChanges(changes, ns));
  }, []);

  useImperativeHandle(
    ref,
    () => ({
      fit: () => {
        viewMoved.current = false;
        rf.fitView({ padding: 0.12, duration: 200, maxZoom: 1.2 });
      },
      relayout: () => setLayoutTick((t) => t + 1),
      focus: (id: string) => {
        const node = nodes.filter((n) => n.id === id);
        const target = node.length ? node : nodes.filter((n) => n.data.d.elementId === id);
        if (!target.length) return false;
        viewMoved.current = true;
        rf.fitView({ nodes: target.map((n) => ({ id: n.id })), padding: 0.6, duration: 300, maxZoom: 1.3 });
        return true;
      },
      exportImage: async (format, fileName) => {
        const viewport = wrapper.current?.querySelector<HTMLElement>('.react-flow__viewport');
        if (!viewport || !nodes.length) return;
        const bounds = getNodesBounds(rf.getNodes());
        const width = Math.ceil(bounds.width + 80);
        const height = Math.ceil(bounds.height + 80);
        const vp = getViewportForBounds(bounds, width, height, 0.2, 2, 0.04);
        const background = getComputedStyle(document.body).getPropertyValue('--canvas').trim() || '#ffffff';
        const opts = {
          backgroundColor: background,
          width,
          height,
          style: { width: `${width}px`, height: `${height}px`, transform: `translate(${vp.x}px, ${vp.y}px) scale(${vp.zoom})` },
        };
        const url = format === 'png' ? await toPng(viewport, { ...opts, pixelRatio: 2 }) : await toSvg(viewport, opts);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${fileName}.${format}`;
        a.click();
      },
    }),
    [rf, nodes],
  );

  const actions = useMemo(() => ({ onToggle, direction: graph?.direction ?? 'RIGHT' }), [onToggle, graph?.direction]);
  const kinds = useMemo(() => [...new Set(edges.map((e) => e.data!.d.kind))] as EdgeKind[], [edges]);

  return (
    <div className="canvas" ref={wrapper}>
      <DiagramActionsContext.Provider value={actions}>
        <ReactFlow
          nodes={viewNodes}
          edges={viewEdges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes}
          onNodesChange={onNodesChange}
          onNodeClick={(_, n) => onSelect((n.data as ElementNodeData).d.elementId ?? null, n.id)}
          onNodeDoubleClick={(_, n) => {
            const id = (n.data as ElementNodeData).d.elementId;
            if (id) onOpen(id);
          }}
          onEdgeClick={(_, e) => {
            const d = (e.data as RoutedEdgeData | undefined)?.d;
            const owner = d?.relationshipIds[0];
            if (owner) onSelect(`rel:${owner}`);
          }}
          onPaneClick={() => onSelect(null)}
          onMoveStart={(e) => {
            if (e) viewMoved.current = true;
          }}
          connectionMode={ConnectionMode.Loose}
          nodesConnectable={false}
          elementsSelectable
          minZoom={0.05}
          maxZoom={3}
          proOptions={{ hideAttribution: true }}
          // large diagrams: mount only the nodes and edges inside the viewport
          onlyRenderVisibleElements={isLargeDiagram({ nodes, edges })}
          fitView
        >
          <Background variant={BackgroundVariant.Dots} gap={18} size={1} color="var(--grid)" />
          <Controls showInteractive={false} position="top-right" />
          <MiniMap pannable zoomable nodeStrokeWidth={2} style={{ width: 150, height: 96 }} position="bottom-left" />
        </ReactFlow>
      </DiagramActionsContext.Provider>
      {!!skipped.length && (
        <div className="notices" style={{ top: 'auto', bottom: 10, left: 170 }} data-testid="skipped-edges">
          <div className="notice more">
            {skipped.length} edge(s) could not be drawn because a node at one end is missing from this view:{' '}
            {skipped.slice(0, 3).join('; ')}
            {skipped.length > 3 ? ' …' : ''}
          </div>
        </div>
      )}
      {!!graph?.notices.length && !hideNotices && (
        <div className="notices">
          <button className="btn small notice-close" onClick={() => setHideNotices(true)} title="Hide notes">
            Hide notes ×
          </button>
          {graph.notices.slice(0, 6).map((n, i) => (
            <div key={i} className={`notice${i > 0 ? ' more' : ''}`}>
              {n}
            </div>
          ))}
          {graph.notices.length > 6 && <div className="notice more">… {graph.notices.length - 6} more (see Diagnostics)</div>}
        </div>
      )}
      {!!kinds.length && (
        <div className="legend" aria-label="Legend">
          {kinds.map((k) => {
            const m = MARKERS[k] ?? {};
            return (
              <span key={k} style={{ display: 'contents' }}>
                <svg width="34" height="10" className={`e-${k}`} style={{ color: 'var(--ec)' }}>
                  <line x1="2" y1="5" x2="30" y2="5" className="sx-edge" style={{ strokeDasharray: m.dash, strokeWidth: m.width }} />
                  {m.end && <g transform="translate(22,0)">{markerShape(m.end)}</g>}
                  {m.start && <g transform="translate(0,0)">{markerShape(m.start)}</g>}
                </svg>
                <span>{EDGE_LEGEND[k]}</span>
              </span>
            );
          })}
        </div>
      )}
      {busy && <div className="busy">Laying out…</div>}
      {error && (
        <div className="busy layout-error" role="alert" data-testid="layout-error">
          Layout failed: {error}
          {graph && (
            <div className="layout-error-detail">
              The diagram ({graph.nodes.length} nodes, {graph.edges.length} edges) could not be laid out and is not
              shown.
            </div>
          )}
        </div>
      )}
    </div>
  );
});
