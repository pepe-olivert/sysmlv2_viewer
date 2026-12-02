/// <reference types="vite/client" />
import type { ElkExtendedEdge, ElkNode, ElkPort } from 'elkjs/lib/elk-api';
import type { Edge, Node } from '@xyflow/react';
import type { DEdge, DNode, DPort, DiagramGraph } from '../diagrams/types';

type Elk = { layout(g: ElkNode): Promise<ElkNode> };

// ELK (~1.4 MB) is loaded on first layout so the application shell renders immediately. In the browser it runs in a
// Web Worker, so laying out a large diagram (several seconds) does not freeze the page; where workers are not
// available (tests under jsdom) the bundled build runs on the calling thread.
let elkInstance: Promise<Elk> | null = null;
function getElk(): Promise<Elk> {
  elkInstance ??=
    typeof Worker === 'undefined'
      ? import('elkjs/lib/elk.bundled.js').then((m) => new m.default())
      : Promise.all([import('elkjs/lib/elk-api.js'), import('elkjs/lib/elk-worker.min.js?url')]).then(
          ([api, worker]) => new api.default({ workerUrl: worker.default }),
        );
  return elkInstance;
}

/**
 * Diagrams whose size (nodes + edges; every labelled edge adds dummy nodes to the layered layout) exceeds this use
 * Brandes-Köpf node placement instead of network simplex, which grows very fast with the edge count. On the Apollo 11
 * model: requirements diagram (~700 nodes, ~1200 edges) 6–9 s -> 1.3–2.7 s; packages diagram (52 nodes, 236 labelled
 * edges) 27 s -> 1.6 s. Smaller diagrams keep network simplex, whose placement is straighter, so their layout is
 * unchanged (the bundled example's largest diagram has 29).
 */
export const LARGE_DIAGRAM_SIZE = 150;
export const isLargeDiagram = (g: { nodes: unknown[]; edges: unknown[] }) => g.nodes.length + g.edges.length > LARGE_DIAGRAM_SIZE;

// Layouts are deterministic for a given graph: the last few are kept so switching back to a view is immediate.
const CACHE_SIZE = 8;
const layoutCache = new Map<string, Promise<LayoutResult>>();
const graphKey = (g: DiagramGraph) => JSON.stringify(g);

export interface Point {
  x: number;
  y: number;
}

export interface PortLayout extends DPort {
  x: number;
  y: number;
}

export interface ElementNodeData extends Record<string, unknown> {
  d: DNode;
  ports: PortLayout[];
  width: number;
  height: number;
}

export interface RoutedEdgeData extends Record<string, unknown> {
  d: DEdge;
  points: Point[];
  labelPos?: Point;
  labelSize?: { width: number; height: number };
}

export interface LayoutResult {
  nodes: Node<ElementNodeData>[];
  edges: Edge<RoutedEdgeData>[];
  width: number;
  height: number;
  /** edges whose source or target node is not part of the graph (a builder defect): not drawn, but reported */
  skippedEdges: DEdge[];
}

const CHAR = 6.9;
const PORT = 10;
const HEADER = 44;
const ROW = 16;
const GROUP_PADDING = '[top=52,left=24,bottom=24,right=24]';

const textWidth = (s: string | undefined, char = CHAR) => (s ? s.length * char : 0);

export const headerHeight = (n: DNode) => HEADER + (n.subtitle ? 14 : 0) + (n.badges?.length ? 18 : 0);

/** Estimate a node's size from its content (the node component renders with the same metrics). */
export function measure(n: DNode): { width: number; height: number } {
  if (n.variant === 'pseudo') return n.title ? { width: Math.max(60, textWidth(n.title) + 24), height: 28 } : { width: 22, height: 22 };
  if (n.variant === 'hub') return { width: Math.max(90, textWidth(n.title) + 20), height: 30 };
  let w = Math.max(150, textWidth(n.title, 8) + 40, textWidth(n.stereotype, 6.2) + 40, textWidth(n.subtitle, 6.6) + 34);
  const badges = (n.badges ?? []).reduce((s, b) => s + textWidth(b.text, 6) + 16, 0);
  w = Math.max(w, badges + 30);
  let h = HEADER + (n.subtitle ? 14 : 0) + (n.badges?.length ? 18 : 0);
  if (n.text) {
    const lineChars = Math.floor((Math.min(Math.max(w, 260), 300) - 24) / 6.4);
    const lines = Math.ceil(n.text.length / Math.max(lineChars, 20));
    w = Math.max(w, 260);
    w = Math.min(w, 300);
    h += lines * 15 + 10;
  }
  for (const c of n.compartments ?? []) {
    h += 20 + c.rows.length * ROW;
    for (const r of c.rows) w = Math.max(w, textWidth(r.text, 6.5) + 28);
  }
  if (n.expandable) h += 4;
  const ports = n.ports ?? [];
  if (ports.length) {
    const west = ports.filter((p) => p.side === 'WEST');
    const east = ports.filter((p) => p.side !== 'WEST');
    const labelW = (ps: DPort[]) => Math.max(0, ...ps.map((p) => textWidth(p.label, 6.4) + 18));
    w = Math.max(w, labelW(west) + labelW(east) + 40);
    h = Math.max(h, headerHeight(n) + Math.max(west.length, east.length) * 24 + 12);
  }
  return { width: Math.ceil(Math.min(w, 460)), height: Math.ceil(h) };
}

function labelSize(text: string | undefined) {
  return text ? { width: Math.min(textWidth(text, 6.2) + 10, 300), height: 16 } : undefined;
}

export function layoutDiagram(g: DiagramGraph): Promise<LayoutResult> {
  const key = graphKey(g);
  const hit = layoutCache.get(key);
  if (hit) {
    // refresh recency
    layoutCache.delete(key);
    layoutCache.set(key, hit);
    return hit;
  }
  const p = computeLayout(g);
  layoutCache.set(key, p);
  // a failed layout is not cached: Re-layout must retry it
  p.catch(() => layoutCache.get(key) === p && layoutCache.delete(key));
  while (layoutCache.size > CACHE_SIZE) layoutCache.delete(layoutCache.keys().next().value!);
  return p;
}

async function computeLayout(g: DiagramGraph): Promise<LayoutResult> {
  const large = isLargeDiagram(g);
  const byId = new Map(g.nodes.map((n) => [n.id, n]));
  const kids = new Map<string | undefined, DNode[]>();
  for (const n of g.nodes) {
    const parent = n.parent && byId.has(n.parent) ? n.parent : undefined;
    if (!kids.has(parent)) kids.set(parent, []);
    kids.get(parent)!.push(n);
  }
  const parentOf = (id: string) => {
    const p = byId.get(id)?.parent;
    return p && byId.has(p) ? p : undefined;
  };
  const ancestors = (id: string | undefined) => {
    const out: (string | undefined)[] = [];
    let cur = id;
    while (cur !== undefined) {
      out.push(cur);
      cur = parentOf(cur);
    }
    out.push(undefined);
    return out;
  };
  // Edges are stored in the lowest common ancestor container of their endpoints
  // (an edge from/to a group node itself lives in the group's parent).
  const lca = (a: string, b: string) => {
    const pa = ancestors(parentOf(a));
    const pb = new Set(ancestors(parentOf(b)));
    return pa.find((x) => pb.has(x));
  };
  const crossHierarchy = g.edges.some((e) => parentOf(e.source) !== parentOf(e.target));
  const edgesIn = new Map<string | undefined, DEdge[]>();
  const skippedEdges: DEdge[] = [];
  for (const e of g.edges) {
    if (!byId.has(e.source) || !byId.has(e.target)) {
      skippedEdges.push(e);
      continue;
    }
    const c = crossHierarchy ? undefined : lca(e.source, e.target);
    if (!edgesIn.has(c)) edgesIn.set(c, []);
    edgesIn.get(c)!.push(e);
  }

  const baseOptions = (dir: string): Record<string, string> => ({
    'elk.algorithm': 'layered',
    'elk.direction': dir,
    'elk.edgeRouting': 'ORTHOGONAL',
    'elk.spacing.nodeNode': '36',
    'elk.layered.spacing.nodeNodeBetweenLayers': '64',
    'elk.spacing.edgeNode': '18',
    'elk.spacing.edgeEdge': '12',
    'elk.layered.spacing.edgeNodeBetweenLayers': '18',
    // Model order is only a tie-breaking heuristic. elkjs 0.9.3 throws "Cannot read properties of undefined
    // (reading 'a')" for every strategy other than NONE when hierarchyHandling is INCLUDE_CHILDREN and an edge
    // crosses a compound-node boundary (group -> own descendant, root node -> nested node, boundary port -> child).
    // Such edges are legitimate (bindings to boundary ports, initial successions, nested-package imports), so the
    // heuristic is disabled for hierarchical layouts instead of removing the edges.
    'elk.layered.considerModelOrder.strategy': crossHierarchy ? 'NONE' : 'NODES_AND_EDGES',
    'elk.layered.crossingMinimization.forceNodeModelOrder': 'false',
    'elk.layered.nodePlacement.strategy': large ? 'BRANDES_KOEPF' : 'NETWORK_SIMPLEX',
    'elk.edgeLabels.placement': 'CENTER',
    'elk.layered.edgeLabels.sideSelection': 'ALWAYS_UP',
  });
  const packOptions: Record<string, string> = {
    'elk.algorithm': 'rectpacking',
    'elk.spacing.nodeNode': '24',
    'elk.aspectRatio': '1.8',
  };

  const toElkEdge = (e: DEdge): ElkExtendedEdge => {
    const ls = labelSize(e.label);
    return {
      id: e.id,
      sources: [e.sourcePort ?? e.source],
      targets: [e.targetPort ?? e.target],
      labels: ls ? [{ id: `${e.id}#label`, text: e.label, ...ls }] : [],
    };
  };

  const build = (n: DNode | undefined): ElkNode => {
    const children = (kids.get(n?.id) ?? []).map((c) => build(c));
    const edges = (edgesIn.get(n?.id) ?? []).map(toElkEdge);
    const options = !crossHierarchy && children.length && !edges.length && n?.variant !== 'context'
      ? { ...packOptions }
      : baseOptions(g.direction);
    const elkNode: ElkNode = { id: n?.id ?? '__root__', children, edges, layoutOptions: options };
    if (n) {
      if (!children.length) {
        const m = measure(n);
        elkNode.width = m.width;
        elkNode.height = m.height;
      } else {
        elkNode.layoutOptions!['elk.padding'] = GROUP_PADDING;
        elkNode.layoutOptions!['elk.nodeSize.constraints'] = 'MINIMUM_SIZE';
        elkNode.layoutOptions!['elk.nodeSize.minimum'] = `(${Math.max(measure(n).width, 200)},120)`;
      }
      if (n.ports?.length) {
        if (children.length) {
          // container size is only known after layout: let ELK distribute boundary ports per side
          elkNode.layoutOptions!['elk.portConstraints'] = 'FIXED_SIDE';
          elkNode.ports = n.ports.map<ElkPort>((p) => ({
            id: p.id, width: PORT, height: PORT, layoutOptions: { 'elk.port.side': p.side },
          }));
        } else {
          // leaf nodes: deterministic slots below the header, one row per port and side
          elkNode.layoutOptions!['elk.portConstraints'] = 'FIXED_POS';
          const top = headerHeight(n) + 6;
          const slot: Record<string, number> = { WEST: 0, EAST: 0, NORTH: 0, SOUTH: 0 };
          elkNode.ports = n.ports.map<ElkPort>((p) => {
            const i = slot[p.side]++;
            const x = p.side === 'WEST' ? -PORT : p.side === 'EAST' ? elkNode.width! : 20 + i * 24;
            const y = p.side === 'NORTH' ? -PORT : p.side === 'SOUTH' ? elkNode.height! : top + i * 24;
            return { id: p.id, width: PORT, height: PORT, x, y, layoutOptions: { 'elk.port.side': p.side } };
          });
        }
      }
    }
    return elkNode;
  };

  const root = build(undefined);
  root.layoutOptions = {
    ...(crossHierarchy ? baseOptions(g.direction) : root.edges?.length || !root.children?.length ? baseOptions(g.direction) : packOptions),
    'elk.hierarchyHandling': crossHierarchy ? 'INCLUDE_CHILDREN' : 'SEPARATE_CHILDREN',
    'elk.padding': '[top=20,left=20,bottom=20,right=20]',
  };
  if (crossHierarchy) {
    // INCLUDE_CHILDREN requires one algorithm for the whole hierarchy
    const force = (n: ElkNode) => {
      const pad = n.layoutOptions?.['elk.padding'];
      const keep = { ...n.layoutOptions };
      n.layoutOptions = { ...keep, ...baseOptions(g.direction) };
      if (pad) n.layoutOptions['elk.padding'] = pad;
      n.children?.forEach(force);
    };
    root.children?.forEach(force);
  }

  const out = await (await getElk()).layout(root);

  // absolute positions of every laid out node
  const abs = new Map<string, Point>();
  const rfNodes: Node<ElementNodeData>[] = [];
  const walk = (n: ElkNode, ox: number, oy: number, parent?: string) => {
    for (const c of n.children ?? []) {
      const x = ox + (c.x ?? 0);
      const y = oy + (c.y ?? 0);
      abs.set(c.id, { x, y });
      const d = byId.get(c.id)!;
      const ports: PortLayout[] = (c.ports ?? []).map((p) => {
        const dp = d.ports!.find((q) => q.id === p.id)!;
        return { ...dp, x: p.x ?? 0, y: p.y ?? 0 };
      });
      rfNodes.push({
        id: c.id,
        type: d.variant === 'pseudo' ? 'pseudo' : d.isGroup ? 'container' : 'element',
        position: { x: c.x ?? 0, y: c.y ?? 0 },
        parentId: parent,
        data: { d, ports, width: c.width ?? 0, height: c.height ?? 0 },
        style: { width: c.width, height: c.height },
        width: c.width,
        height: c.height,
        draggable: true,
        selectable: !!d.elementId,
        zIndex: d.isGroup ? 0 : 1,
      });
      walk(c, x, y, c.id);
    }
  };
  walk(out, 0, 0);
  abs.set('__root__', { x: 0, y: 0 });

  const rfEdges: Edge<RoutedEdgeData>[] = [];
  const edgeById = new Map(g.edges.map((e) => [e.id, e]));
  const collect = (n: ElkNode) => {
    for (const e of n.edges ?? []) {
      const d = edgeById.get(e.id);
      if (!d) continue;
      const container = (e as ElkExtendedEdge & { container?: string }).container ?? n.id;
      const off = abs.get(container) ?? { x: 0, y: 0 };
      const points: Point[] = [];
      for (const s of e.sections ?? []) {
        points.push({ x: s.startPoint.x + off.x, y: s.startPoint.y + off.y });
        for (const b of s.bendPoints ?? []) points.push({ x: b.x + off.x, y: b.y + off.y });
        points.push({ x: s.endPoint.x + off.x, y: s.endPoint.y + off.y });
      }
      const lab = e.labels?.[0];
      rfEdges.push({
        id: e.id,
        source: d.source,
        target: d.target,
        sourceHandle: d.sourcePort ?? 'out',
        targetHandle: d.targetPort ?? 'in',
        type: 'routed',
        data: {
          d,
          points,
          labelPos: lab && lab.x !== undefined ? { x: lab.x + off.x, y: (lab.y ?? 0) + off.y } : undefined,
          labelSize: lab ? { width: lab.width ?? 0, height: lab.height ?? 0 } : undefined,
        },
        zIndex: 2,
      });
    }
    n.children?.forEach(collect);
  };
  collect(out);

  return { nodes: rfNodes, edges: rfEdges, width: out.width ?? 0, height: out.height ?? 0, skippedEdges };
}
