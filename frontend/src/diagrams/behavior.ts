import { kindGroup, type ModelIndex } from '../model/ModelIndex';
import type { IRElement } from '../model/types';
import { elementNode } from './common';
import type { DEdge, DNode, DiagramGraph, Direction } from './types';

const BEHAVIOR_GROUPS = new Set(['action', 'state']);
const isBehavior = (el: IRElement) =>
  BEHAVIOR_GROUPS.has(kindGroup(el.kind)) && el.kind !== 'TransitionUsage' && (el.category === 'definition' || el.category === 'usage');

/** Behaviour view: containment of actions/states plus explicitly modeled transitions and successions. */
export function buildBehavior(index: ModelIndex, direction: Direction = 'RIGHT'): DiagramGraph {
  const nodes: DNode[] = [];
  const edges: DEdge[] = [];
  const notices: string[] = [];
  const present = new Set<string>();

  const add = (el: IRElement, parent?: string) => {
    const kids = index.children(el.id).filter(isBehavior);
    const n = elementNode(index, el, el.id, { parent, isGroup: kids.length > 0 });
    if (n.isGroup) n.variant = 'group';
    nodes.push(n);
    present.add(el.id);
    for (const k of kids) add(k, el.id);
  };
  for (const el of index.model.elements) {
    if (!isBehavior(el)) continue;
    const owner = el.owner ? index.get(el.owner) : undefined;
    if (owner && isBehavior(owner)) continue; // nested: added by its container
    add(el);
  }

  const pseudo = (owner: string, kind: 'initial' | 'start', label?: string) => {
    const id = `${kind}:${owner}`;
    if (!present.has(id)) {
      present.add(id);
      nodes.push({ id, variant: 'pseudo', group: 'state', title: label ?? '', parent: present.has(owner) ? owner : undefined });
    }
    return id;
  };

  const skipped: string[] = [];
  for (const r of index.model.relationships) {
    if (!['Transition', 'Succession', 'EntryTransition', 'InitialSuccession'].includes(r.type)) continue;
    let src = r.source;
    let tgt = r.target;
    if (r.type === 'EntryTransition' && r.owner) src = pseudo(r.owner, 'initial');
    if (r.type === 'InitialSuccession' && r.owner) {
      src = pseudo(r.owner, 'initial');
      if (!tgt && r.targetRef) tgt = pseudo(r.owner, 'start', r.targetRef.text);
    }
    if (r.type === 'Succession' && !src && r.sourceRef?.text && r.owner) src = pseudo(r.owner, 'start', r.sourceRef.text);
    if (!src || !tgt || !present.has(src) || !present.has(tgt)) {
      skipped.push(`${r.type} at ${r.location.file}:${r.location.line}: ${r.message ?? 'end not shown in this view'}`);
      continue;
    }
    const a = r.attributes ?? {};
    const label = r.type === 'Transition'
      ? [a.trigger ? String(a.trigger) : '', a.guard ? `[${a.guard}]` : '', a.effect ? `/ ${a.effect}` : ''].filter(Boolean).join(' ')
      : a.guard ? `[${a.guard}]` : undefined;
    const transitionEl = r.owner ? index.get(r.owner) : undefined;
    edges.push({
      id: r.id, source: src, target: tgt,
      kind: r.type === 'Transition' ? 'transition' : r.type === 'Succession' ? 'succession' : 'initial',
      label: [transitionEl?.kind === 'TransitionUsage' ? transitionEl.name : null, label].filter(Boolean).join(': ') || undefined,
      relationshipIds: [r.id], status: r.status,
    });
  }

  // perform / exhibit references between behaviours that are both shown
  for (const n of nodes) {
    if (!n.elementId) continue;
    const el = index.get(n.elementId)!;
    if (el.kind !== 'PerformActionUsage' && el.kind !== 'ExhibitStateUsage') continue;
    for (const r of index.outgoing(el.id, 'ReferenceSubsetting')) {
      if (r.target && present.has(r.target)) {
        edges.push({ id: r.id, source: el.id, target: r.target, kind: 'perform', label: `«${el.keyword}»`, relationshipIds: [r.id] });
      }
    }
  }

  if (!nodes.length) notices.push('The model contains no actions or states.');
  else if (!edges.length) {
    notices.push('No transitions, successions or control flows are modeled. Showing behaviour containment only — '
      + 'no state machine or ordering is inferred from names.');
  }
  if (skipped.length) notices.push(...skipped);
  return { nodes, edges, notices, direction };
}
