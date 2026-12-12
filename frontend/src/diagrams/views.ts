import { CONNECTOR_REL_TYPES, kindGroup, type ModelIndex } from '../model/ModelIndex';
import { viewDetails, type IRElement, type IRRelationship } from '../model/types';
import { elementNode } from './common';
import { portDirection } from './connections';
import { dependencyLabel } from './requirements';
import type { DEdge, DNode, DPort, DiagramGraph, Direction, EdgeKind } from './types';

/** Members drawn as edges (their relationships), not as boxes. */
const EDGE_ELEMENT_KINDS = new Set([
  'ConnectionUsage', 'InterfaceUsage', 'FlowConnectionUsage', 'SuccessionFlowConnectionUsage', 'Message',
  'BindingConnectorAsUsage', 'AllocationUsage', 'FlowUsage', 'SuccessionFlowUsage', 'SuccessionAsUsage',
  'TransitionUsage',
]);

const EDGE_KIND: Record<string, EdgeKind> = {
  Connection: 'connection', Interface: 'interface', Flow: 'flow', SuccessionFlow: 'flow', Message: 'flow',
  Binding: 'binding', Allocation: 'allocation', ConnectorEnd: 'connection',
  Succession: 'succession', Transition: 'transition', Dependency: 'dependency',
};

const RENDERINGS: Record<string, 'interconnection' | 'tree'> = {
  'Views::asInterconnectionDiagram': 'interconnection',
  'Views::asTreeDiagram': 'tree',
};

/** All view usages of the model (the views the user can open), in model order. */
export function viewUsages(index: ModelIndex): IRElement[] {
  return index.model.elements.filter((e) => e.kind === 'ViewUsage' && viewDetails(e));
}

/**
 * A SysML v2 view as a diagram: exactly the elements the view exposes and its filters keep (computed by the
 * backend, details.view), drawn with the view's rendering. Interconnection: members nested in the member that owns
 * them, with ports on parts, and the modeled connections, successions, transitions and dependencies between them.
 * Tree: members as boxes with composition edges from the member that owns them.
 */
export function buildView(index: ModelIndex, viewId: string, direction: Direction = 'RIGHT'): DiagramGraph {
  const nodes: DNode[] = [];
  const edges: DEdge[] = [];
  const notices: string[] = [];
  const view = index.get(viewId);
  const details = viewDetails(view);
  if (!view || !details) return { nodes, edges, notices: ['No view selected.'], direction };

  const rendering = details.rendering ? RENDERINGS[details.rendering] : undefined;
  if (details.rendering && !rendering) {
    notices.push(`Rendering ${details.rendering} is not supported; the view is drawn as an interconnection diagram.`);
  }
  const tree = rendering === 'tree';
  for (const f of details.filters) {
    if (!f.supported) notices.push(`Filter '${f.text}' is not applied: ${f.reason ?? 'not supported'}.`);
  }
  for (const id of details.exposes) {
    const r = index.relById.get(id);
    if (r && r.status !== 'resolved') notices.push(`Expose '${String(r.attributes?.text ?? r.targetRef?.text ?? '')}' is not resolved: ${r.message ?? r.status}.`);
  }

  const memberIds = new Set(details.members);
  const shown = details.members.map((id) => index.get(id)).filter((e): e is IRElement => !!e)
    .filter((e) => e.category !== 'relationship' && !EDGE_ELEMENT_KINDS.has(e.kind));
  const shownIds = new Set(shown.map((e) => e.id));
  // the nearest shown element that owns an element (nesting in interconnection, composition edges in tree)
  const shownOwner = (el: IRElement): string | undefined => {
    let cur = el.owner ? index.get(el.owner) : undefined;
    while (cur && !shownIds.has(cur.id)) cur = cur.owner ? index.get(cur.owner) : undefined;
    return cur?.id;
  };
  const hasShownChild = new Set(shown.map(shownOwner).filter((x): x is string => !!x));

  const ports = new Map<string, Map<string, DPort>>(); // node id -> port element id -> port
  for (const el of shown) {
    const parent = tree ? undefined : shownOwner(el);
    const isGroup = !tree && hasShownChild.has(el.id);
    const n = elementNode(index, el, el.id, { parent, isGroup });
    if (isGroup) n.variant = 'group';
    const g = kindGroup(el.kind);
    if (!tree && (g === 'part' || g === 'item')) {
      const slots = new Map<string, DPort>();
      for (const p of index.effectiveFeatures(el.id).filter((x) => x.el.kind === 'PortUsage' && !shownIds.has(x.el.id))) {
        const port: DPort = { id: `${el.id}::${p.el.id}`, elementId: p.el.id, label: p.el.name ?? '?', side: 'EAST',
          direction: portDirection(index, p.el.id), typeLabel: index.typeLabel(p.el.id) ?? undefined, inherited: !!p.inheritedFrom };
        if (port.direction === 'in') port.side = 'WEST';
        slots.set(p.el.id, port);
      }
      if (slots.size) {
        n.ports = [...slots.values()];
        ports.set(el.id, slots);
      }
    }
    nodes.push(n);
  }

  if (tree) {
    for (const el of shown) {
      const owner = shownOwner(el);
      if (owner) edges.push({ id: `tree:${owner}->${el.id}`, source: owner, target: el.id, kind: 'composition', relationshipIds: [] });
    }
  } else {
    // an end is drawn on the first element of its path that is shown (a part, a state, ...), at its port if the next
    // element of the path is one of the part's ports; ends that reach no shown element are not redirected
    const endpoint = (path: string[] | undefined): { node: string; port?: string } | null => {
      if (!path?.length) return null;
      for (let i = 0; i < path.length; i++) {
        if (!shownIds.has(path[i])) continue;
        const port = i + 1 < path.length ? ports.get(path[i])?.get(path[i + 1]) : undefined;
        return { node: path[i], port: port?.id };
      }
      const last = index.get(path[path.length - 1]);
      if (last?.kind === 'PortUsage' && last.owner && ports.get(last.owner)?.has(last.id)) {
        return { node: last.owner, port: ports.get(last.owner)!.get(last.id)!.id };
      }
      return null;
    };
    const pathOf = (r: IRRelationship, side: 'source' | 'target') => {
      const path = side === 'source' ? r.sourcePath : r.targetPath;
      const id = side === 'source' ? r.source : r.target;
      return path?.length ? path : id ? [id] : undefined;
    };
    // pseudo nodes (initial, start, done) of the action or state that owns a succession or transition: the owner of
    // an anonymous succession usage, nested in the owner when it is shown, at the top level otherwise
    const contextOf = (id: string | null): string | undefined => {
      let cur = index.get(id);
      while (cur && (EDGE_ELEMENT_KINDS.has(cur.kind) || cur.category === 'relationship')) cur = index.get(cur.owner);
      return cur?.id;
    };
    const pseudo = (owner: string | null, kind: 'initial' | 'start' | 'done'): string | null => {
      const ctx = contextOf(owner);
      if (!ctx) return null;
      const id = `${kind}:${ctx}`;
      if (!nodes.some((n) => n.id === id)) {
        nodes.push({ id, variant: 'pseudo', group: 'state', title: kind === 'initial' ? '' : kind, parent: shownIds.has(ctx) ? ctx : undefined });
      }
      return id;
    };
    // an end at the inherited 'start' / 'done' of the context (library feature, or unresolved without the library)
    const startOrDone = (id: string | null, ref: { text: string } | undefined): 'start' | 'done' | null => {
      if (id && !index.isLibrary(id)) return null;
      const name = id ? index.get(id)?.name : ref?.text;
      return name === 'start' || name === 'done' ? name : null;
    };
    let skipped = 0;
    for (const r of index.model.relationships) {
      // 'entry; then s;' of a state: an initial pseudo node of the state machine
      if ((r.type === 'EntryTransition' || r.type === 'InitialSuccession') && r.owner) {
        const tgt = endpoint(pathOf(r, 'target'));
        const src = tgt ? pseudo(r.owner, 'initial') : null;
        if (tgt && src) edges.push({ id: r.id, source: src, target: tgt.node, kind: 'initial', relationshipIds: [r.id], status: r.status });
        continue;
      }
      if (r.type === 'Succession' || r.type === 'Transition') {
        // 'first start then a;' / 'then done;': drawn from / to the context's start / done when the other end is shown
        const s = startOrDone(r.source, r.sourceRef);
        const t = startOrDone(r.target, r.targetRef);
        if (s || t) {
          const other = endpoint(pathOf(r, s ? 'target' : 'source'));
          const p = other ? pseudo(r.owner, (s ?? t)!) : null;
          if (other && p && !(s && t)) {
            edges.push({ id: r.id, source: s ? p : other.node, target: s ? other.node : p, kind: s ? 'initial' : 'succession',
              relationshipIds: [r.id], status: r.status });
          }
          continue;
        }
      }
      const kind = EDGE_KIND[r.type];
      if (!kind || (!CONNECTOR_REL_TYPES.has(r.type) && !['Succession', 'Transition', 'Dependency'].includes(r.type))) continue;
      if (r.type === 'ConnectorEnd') continue; // n-ary connectors: not drawn in views
      const src = endpoint(pathOf(r, 'source'));
      const tgt = endpoint(pathOf(r, 'target'));
      if (!src || !tgt) {
        // a relationship of a member connector whose ends are not shown is reported; other model relationships are
        // simply not part of this view
        if (r.owner && memberIds.has(r.owner)) skipped += 1;
        continue;
      }
      if (src.node === tgt.node && !src.port && !tgt.port) continue;
      const owner = r.owner ? index.get(r.owner) : undefined;
      const a = r.attributes ?? {};
      let label: string | undefined;
      if (r.type === 'Dependency') label = dependencyLabel(r);
      else if (r.type === 'Transition') {
        label = [owner?.kind === 'TransitionUsage' ? owner.name : null,
          [a.trigger ? String(a.trigger) : '', a.guard ? `[${a.guard}]` : '', a.effect ? `/ ${a.effect}` : ''].filter(Boolean).join(' ')]
          .filter(Boolean).join(': ') || undefined;
      } else if (CONNECTOR_REL_TYPES.has(r.type)) {
        label = owner?.name ?? (owner && index.typeLabel(owner.id) ? `: ${index.typeLabel(owner.id)}` : undefined);
      } else if (a.guard) label = `[${a.guard}]`;
      edges.push({ id: r.id, source: src.node, target: tgt.node, sourcePort: src.port, targetPort: tgt.port, kind, label,
        relationshipIds: [r.id], status: r.status });
    }
    if (skipped) notices.push(`${skipped} relationship(s) of connectors in this view connect elements the view does not show.`);
  }

  if (!details.exposes.length) notices.push('This view exposes nothing.');
  else if (!details.members.length) notices.push('No exposed element passes the view\'s filters.');
  else if (!nodes.length) notices.push('The view only exposes relationships (connectors, successions); there are no elements to draw them between.');
  return { nodes, edges, notices, direction };
}
