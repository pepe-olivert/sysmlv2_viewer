import { kindGroup, type ModelIndex } from '../model/ModelIndex';
import { elementNode, featureCompartments } from './common';
import type { DEdge, DNode, DiagramGraph, Direction } from './types';

export interface StructureOptions {
  rootId: string;
  mode: 'usage' | 'definition';
  /** explicit expand/collapse choices, keyed by node id */
  expandState: Record<string, boolean>;
  defaultDepth: number;
  showAttributes: boolean;
  showPorts: boolean;
  showDefinitions: boolean;
  direction?: Direction;
}

export const DEFAULT_STRUCTURE_OPTIONS: Omit<StructureOptions, 'rootId'> = {
  mode: 'usage',
  expandState: {},
  defaultDepth: 2,
  showAttributes: true,
  showPorts: true,
  showDefinitions: false,
};

const isStructural = (kind: string) => kindGroup(kind) === 'part' || kind === 'ItemUsage';

/** Part features of an element (owned and inherited), used as decomposition children. */
export function partChildren(index: ModelIndex, elementId: string) {
  return index.effectiveFeatures(elementId).filter((f) => isStructural(f.el.kind) && f.el.kind !== 'ItemUsage');
}

export function defaultStructureRoot(index: ModelIndex): string | undefined {
  return index.structureRoots()[0]?.id;
}

export function buildStructure(index: ModelIndex, opts: StructureOptions): DiagramGraph {
  return opts.mode === 'definition' ? buildDefinitionTree(index, opts) : buildUsageTree(index, opts);
}

/** Decomposition tree: root -> owned/inherited part features -> their part features ... */
function buildUsageTree(index: ModelIndex, opts: StructureOptions): DiagramGraph {
  const nodes: DNode[] = [];
  const edges: DEdge[] = [];
  const notices: string[] = [];
  const root = index.get(opts.rootId);
  if (!root) return { nodes, edges, notices: [`Element ${opts.rootId} not found`], direction: opts.direction ?? 'DOWN' };
  const defNodes = new Set<string>();

  const visit = (elementId: string, nodeId: string, depth: number, trail: string[], inherited: boolean) => {
    const el = index.get(elementId)!;
    const children = partChildren(index, elementId);
    const expanded = opts.expandState[nodeId] ?? depth < opts.defaultDepth;
    const node = elementNode(index, el, nodeId, {
      compartments: featureCompartments(index, elementId, { attributes: opts.showAttributes, ports: opts.showPorts }),
      expandable: children.length > 0,
      expanded: children.length > 0 && expanded,
      inherited,
    });
    if (inherited) node.badges = [...(node.badges ?? []), { text: 'inherited', tone: 'muted' }];
    nodes.push(node);

    if (opts.showDefinitions) {
      for (const t of index.types(elementId)) {
        const defId = `def:${t.id}`;
        if (!defNodes.has(defId)) {
          defNodes.add(defId);
          nodes.push(elementNode(index, t, defId, {
            compartments: featureCompartments(index, t.id, { attributes: false, ports: false }),
          }));
        }
        const typing = index.outgoing(elementId, 'FeatureTyping').map((r) => r.id);
        edges.push({ id: `${nodeId}=>${defId}`, source: nodeId, target: defId, kind: 'typing', relationshipIds: typing });
      }
    }

    if (!expanded) return;
    for (const child of children) {
      if (trail.includes(child.el.id)) {
        notices.push(`Recursive composition at ${child.el.id} is not expanded further.`);
        continue;
      }
      const childNodeId = `${nodeId}/${child.el.id}`;
      visit(child.el.id, childNodeId, depth + 1, [...trail, child.el.id], !!child.inheritedFrom);
      edges.push({
        id: `${nodeId}->${childNodeId}`,
        source: nodeId,
        target: childNodeId,
        kind: 'composition',
        label: child.el.multiplicity?.text,
        relationshipIds: [],
      });
    }
  };

  visit(root.id, root.id, 0, [root.id], false);
  if (!partChildren(index, root.id).length) {
    notices.push(`${index.label(root.id)} has no part features (owned or inherited).`);
  }
  return { nodes, edges, notices, direction: opts.direction ?? 'DOWN' };
}

/** Definition-level view: part definitions, their typed part features and specializations. */
function buildDefinitionTree(index: ModelIndex, opts: StructureOptions): DiagramGraph {
  const nodes: DNode[] = [];
  const edges: DEdge[] = [];
  const present = new Set<string>();
  const add = (id: string) => {
    if (present.has(id)) return;
    const el = index.get(id);
    if (!el) return;
    present.add(id);
    nodes.push(elementNode(index, el, id, {
      compartments: featureCompartments(index, id, { attributes: opts.showAttributes, ports: opts.showPorts }),
    }));
  };
  const defs = index.model.elements.filter((e) => e.kind === 'PartDefinition');
  defs.forEach((d) => add(d.id));
  for (const d of defs) {
    for (const u of index.children(d.id).filter((c) => c.kind === 'PartUsage')) {
      const types = index.types(u.id);
      const label = `${u.name ?? ''}${u.multiplicity ? ` ${u.multiplicity.text}` : ''}`;
      if (types.length) {
        for (const t of types) {
          add(t.id);
          edges.push({ id: `${d.id}->${u.id}->${t.id}`, source: d.id, target: t.id, kind: 'composition', label,
            relationshipIds: index.outgoing(u.id, 'FeatureTyping').map((r) => r.id) });
        }
      } else {
        add(u.id); // untyped part usage: shown as itself
        edges.push({ id: `${d.id}->${u.id}`, source: d.id, target: u.id, kind: 'composition',
          label: u.multiplicity?.text, relationshipIds: [] });
      }
    }
    for (const r of index.outgoing(d.id, 'Subclassification')) {
      if (r.target) {
        add(r.target);
        edges.push({ id: r.id, source: d.id, target: r.target, kind: 'specialization', relationshipIds: [r.id] });
      }
    }
  }
  // package-level part usages (system roots) and what they are defined by
  for (const rootId of index.model.summary.systemRoots) {
    add(rootId);
    for (const r of index.outgoing(rootId, 'FeatureTyping')) {
      if (r.target && present.has(r.target)) {
        edges.push({ id: r.id, source: rootId, target: r.target, kind: 'typing', relationshipIds: [r.id] });
      }
    }
  }
  return { nodes, edges, notices: [], direction: opts.direction ?? 'DOWN' };
}
