import { CONNECTOR_REL_TYPES, kindGroup, type ModelIndex } from '../model/ModelIndex';
import type { IRRelationship } from '../model/types';
import { elementNode } from './common';
import type { DEdge, DNode, DPort, DiagramGraph, Direction, EdgeKind } from './types';

const CONNECTOR_KINDS = new Set([
  'ConnectionUsage', 'InterfaceUsage', 'FlowConnectionUsage', 'SuccessionFlowConnectionUsage', 'Message',
  'BindingConnectorAsUsage', 'AllocationUsage',
  'FlowUsage', 'SuccessionFlowUsage', // SysML 2026-08 names of the flow connection usages
]);

const EDGE_KIND: Record<string, EdgeKind> = {
  Connection: 'connection',
  Interface: 'interface',
  Flow: 'flow',
  SuccessionFlow: 'flow',
  Message: 'flow',
  Binding: 'binding',
  Allocation: 'allocation',
  ConnectorEnd: 'connection',
};

/** Elements whose (owned or inherited) features include connectors. */
export function connectionContexts(index: ModelIndex): string[] {
  const out: string[] = [];
  for (const el of index.model.elements) {
    if (el.category !== 'definition' && el.category !== 'usage') continue;
    if (index.effectiveFeatures(el.id).some((f) => CONNECTOR_KINDS.has(f.el.kind))) out.push(el.id);
  }
  // prefer system roots, then usages, then definitions
  const roots = new Set(index.model.summary.systemRoots);
  return out.sort((a, b) => Number(roots.has(b)) - Number(roots.has(a)));
}

/** Direction of a port from the directed features of its port definition (explicit model data only). */
export function portDirection(index: ModelIndex, portId: string): DPort['direction'] {
  const typing = index.outgoing(portId, 'FeatureTyping')[0];
  const conjugated = !!typing?.targetRef?.conjugated;
  const dirs = new Set<string>();
  for (const t of index.types(portId)) {
    for (const f of index.effectiveFeatures(t.id)) {
      const d = f.el.modifiers?.direction;
      if (typeof d === 'string') dirs.add(d);
    }
  }
  const own = index.get(portId)?.modifiers?.direction;
  if (typeof own === 'string') dirs.add(own);
  if (dirs.size !== 1) return dirs.size ? 'inout' : undefined;
  const d = [...dirs][0] as 'in' | 'out' | 'inout';
  if (!conjugated || d === 'inout') return d;
  return d === 'in' ? 'out' : 'in';
}

export function buildConnections(index: ModelIndex, contextId: string, direction: Direction = 'RIGHT'): DiagramGraph {
  const nodes: DNode[] = [];
  const edges: DEdge[] = [];
  const notices: string[] = [];
  const ctx = index.get(contextId);
  if (!ctx) return { nodes, edges, notices: ['No context selected.'], direction };

  const feats = index.effectiveFeatures(contextId);
  const featIds = feats.map((f) => f.el.id);
  const redef = index.redefinitionMap(featIds);
  const canonical = (id: string) => redef.get(id) ?? id;

  const ctxNodeId = `ctx:${ctx.id}`;
  const ctxNode = elementNode(index, ctx, ctxNodeId, { variant: 'context', isGroup: true, ports: [] });
  nodes.push(ctxNode);

  // part nodes and their ports
  const partNode = new Map<string, DNode>(); // feature id (canonical) -> node
  const portSlots = new Map<string, Map<string, DPort>>(); // node id -> port element id -> port
  for (const f of feats) {
    if (kindGroup(f.el.kind) !== 'part' && f.el.kind !== 'ItemUsage') continue;
    const n = elementNode(index, f.el, `part:${f.el.id}`, { parent: ctxNodeId, inherited: !!f.inheritedFrom, ports: [] });
    if (f.inheritedFrom) n.badges = [...(n.badges ?? []), { text: 'inherited', tone: 'muted' }];
    nodes.push(n);
    partNode.set(f.el.id, n);
    const slots = new Map<string, DPort>();
    for (const p of index.effectiveFeatures(f.el.id).filter((x) => x.el.kind === 'PortUsage')) {
      const port: DPort = {
        id: `${n.id}::${p.el.id}`,
        elementId: p.el.id,
        label: p.el.name ?? '?',
        side: 'EAST',
        direction: portDirection(index, p.el.id),
        typeLabel: index.typeLabel(p.el.id) ?? undefined,
        inherited: !!p.inheritedFrom,
      };
      slots.set(p.el.id, port);
      n.ports!.push(port);
    }
    portSlots.set(n.id, slots);
  }
  // boundary ports of the context itself
  const ctxSlots = new Map<string, DPort>();
  for (const p of feats.filter((x) => x.el.kind === 'PortUsage')) {
    const port: DPort = { id: `${ctxNodeId}::${p.el.id}`, elementId: p.el.id, label: p.el.name ?? '?', side: 'WEST',
      direction: portDirection(index, p.el.id), typeLabel: index.typeLabel(p.el.id) ?? undefined };
    ctxSlots.set(p.el.id, port);
    ctxNode.ports!.push(port);
  }
  portSlots.set(ctxNodeId, ctxSlots);

  const endpoint = (path: string[] | undefined): { node: string; port?: string; extra?: string } | null => {
    if (!path?.length) return null;
    const head = canonical(path[0]);
    const pn = partNode.get(head);
    if (pn) {
      if (path.length === 1) return { node: pn.id };
      const port = portSlots.get(pn.id)?.get(path[1]);
      const rest = path.slice(port ? 2 : 1).map((p) => index.get(p)?.name ?? p);
      return { node: pn.id, port: port?.id, extra: rest.length ? rest.join('.') : undefined };
    }
    const cport = ctxSlots.get(head);
    if (cport) return { node: ctxNodeId, port: cport.id };
    return null;
  };

  const usage = new Map<string, { asSource: number; asTarget: number }>();
  const unresolved: string[] = [];
  const connectors = feats.filter((f) => CONNECTOR_KINDS.has(f.el.kind));
  for (const c of connectors) {
    const rels = index.ownedRelationships(c.el.id).filter((r) => CONNECTOR_REL_TYPES.has(r.type));
    const binary = rels.filter((r) => r.type !== 'ConnectorEnd');
    const label = connectorLabel(index, c.el.id, binary[0]);
    for (const r of binary) {
      const src = endpoint(r.sourcePath ?? (r.source ? [r.source] : undefined));
      const tgt = endpoint(r.targetPath ?? (r.target ? [r.target] : undefined));
      if (r.status !== 'resolved' || !src || !tgt) {
        unresolved.push(`${index.label(c.el.id)} (${r.type}): ${r.message ?? 'endpoint is not a part or port of this context'}`);
        continue;
      }
      const extras = [src.extra, tgt.extra].filter(Boolean).join(' → ');
      edges.push({
        id: r.id,
        source: src.node,
        target: tgt.node,
        sourcePort: src.port,
        targetPort: tgt.port,
        kind: EDGE_KIND[r.type] ?? 'connection',
        label: [label, extras].filter(Boolean).join(' ') || undefined,
        relationshipIds: [r.id],
        status: r.status,
      });
      for (const [p, role] of [[src.port, 'asSource'], [tgt.port, 'asTarget']] as const) {
        if (!p) continue;
        const u = usage.get(p) ?? { asSource: 0, asTarget: 0 };
        u[role] += 1;
        usage.set(p, u);
      }
    }
    // n-ary connectors: hub node with one edge per end
    const ends = rels.filter((r) => r.type === 'ConnectorEnd');
    if (ends.length) {
      const hubId = `hub:${c.el.id}`;
      nodes.push({ id: hubId, elementId: c.el.id, parent: ctxNodeId, variant: 'hub', group: 'connection',
        title: index.label(c.el.id), stereotype: `«${c.el.keyword ?? 'connection'}»` });
      for (const r of ends) {
        const tgt = endpoint(r.targetPath ?? (r.target ? [r.target] : undefined));
        if (r.status !== 'resolved' || !tgt) {
          unresolved.push(`${index.label(c.el.id)} end ${r.targetRef?.text ?? ''}: ${r.message ?? 'not drawable'}`);
          continue;
        }
        edges.push({ id: r.id, source: hubId, target: tgt.node, targetPort: tgt.port, kind: EDGE_KIND[r.type] ?? 'connection',
          relationshipIds: [r.id], status: r.status });
      }
    }
  }

  // port sides: explicit direction first, otherwise by role in drawn connections
  for (const n of nodes) {
    for (const p of n.ports ?? []) {
      if (n.id === ctxNodeId) {
        p.side = p.direction === 'out' ? 'EAST' : 'WEST';
        continue;
      }
      if (p.direction === 'in') p.side = 'WEST';
      else if (p.direction === 'out') p.side = 'EAST';
      else {
        const u = usage.get(p.id);
        p.side = u && u.asTarget > u.asSource ? 'WEST' : 'EAST';
      }
    }
  }

  if (!connectors.length) notices.push(`${index.label(contextId)} has no connectors (owned or inherited).`);
  if (unresolved.length) {
    notices.push(`${unresolved.length} connector(s) could not be drawn — see Diagnostics:`);
    notices.push(...unresolved);
  }
  return { nodes, edges, notices, direction };
}

function connectorLabel(index: ModelIndex, connectorId: string, rel?: IRRelationship): string {
  const el = index.get(connectorId)!;
  const parts: string[] = [];
  if (el.name) parts.push(el.name);
  const type = index.typeLabel(connectorId);
  if (type) parts.push(`: ${type}`);
  const payload = el.details?.payload as { text?: string } | undefined;
  if (payload?.text) parts.push(`of ${payload.text}`);
  if (!parts.length && rel?.type && rel.type !== 'Connection') parts.push(`«${el.keyword ?? rel.type.toLowerCase()}»`);
  return parts.join(' ');
}
