import { kindGroup, type ModelIndex } from '../model/ModelIndex';
import type { IRElement, IRRelationship } from '../model/types';
import { elementNode, truncate } from './common';
import type { DEdge, DNode, DiagramGraph, Direction } from './types';

const REQ_KINDS = new Set(['RequirementDefinition', 'RequirementUsage', 'ConcernDefinition', 'ConcernUsage']);

export function isRequirement(el: IRElement): boolean {
  return REQ_KINDS.has(el.kind);
}

export const CLAIM_NOTE = 'Satisfaction claim: a design assertion made in the model (satisfy). It is not verification evidence.';
export const PLANNED_NOTE =
  'Planned verification: a verification case defined in the model. It is not executed by the model; executed evidence is recorded outside the SysML model.';

/** How a traceability construct must be read; null for everything else. Driven by IR kinds and relationship types only. */
export function traceSemantics(kindOrRelType: string): { kind: 'claim' | 'planned'; note: string } | null {
  if (kindOrRelType === 'Satisfy' || kindOrRelType === 'SatisfyRequirementUsage') return { kind: 'claim', note: CLAIM_NOTE };
  if (['Verify', 'VerificationCaseDefinition', 'VerificationCaseUsage', 'RequirementVerificationUsage'].includes(kindOrRelType)) {
    return { kind: 'planned', note: PLANNED_NOTE };
  }
  return null;
}

/** Satisfy/verify relationships that target a requirement or, for a definition, any of its usages. */
export function requirementTraces(index: ModelIndex, id: string): { claims: IRRelationship[]; planned: IRRelationship[] } {
  const targets = [id, ...index.incoming(id, 'FeatureTyping').map((r) => r.source).filter((s): s is string => !!s)];
  return {
    claims: targets.flatMap((t) => index.incoming(t, 'Satisfy')),
    planned: targets.flatMap((t) => index.incoming(t, 'Verify')),
  };
}

export interface RequirementRow {
  id: string;
  reqId: string | null;
  reqIdSource: 'shortName' | 'catalog' | null;
  name: string;
  kind: string;
  text: string | null;
  textSource: 'documentation' | 'catalog' | null;
  definedBy: string[];
  usages: string[];
  satisfiedBy: string[];
  verifiedBy: string[];
  catalog?: Record<string, unknown>;
}

export function requirementText(index: ModelIndex, id: string): { text: string; source: 'documentation' | 'catalog' } | null {
  const el = index.get(id);
  if (el?.documentation?.length) return { text: el.documentation.join('\n'), source: 'documentation' };
  const cat = index.catalogByElement.get(id);
  if (cat?.fields?.statement) return { text: String(cat.fields.statement), source: 'catalog' };
  for (const t of index.types(id)) {
    const inherited = requirementText(index, t.id);
    if (inherited) return inherited;
  }
  return null;
}

export function requirementRows(index: ModelIndex): RequirementRow[] {
  return index.model.elements.filter(isRequirement).map((el) => {
    const rid = index.requirementId(el.id);
    const text = requirementText(index, el.id);
    const cat = index.catalogByElement.get(el.id);
    return {
      id: el.id,
      reqId: rid?.id ?? null,
      reqIdSource: rid?.source ?? null,
      name: el.name ?? index.label(el.id),
      kind: el.kind,
      text: text?.text ?? null,
      textSource: text?.source ?? null,
      definedBy: index.types(el.id).map((t) => t.id),
      usages: index.incoming(el.id, 'FeatureTyping').map((r) => r.source!).filter(Boolean),
      satisfiedBy: index.incoming(el.id, 'Satisfy').map((r) => r.source ?? r.sourceRef?.text ?? '?'),
      verifiedBy: index.incoming(el.id, 'Verify').map((r) => r.source ?? '?'),
      catalog: cat?.fields,
    };
  });
}

/**
 * «refinement» for '#refinement dependency ...' (the prefix metadata as written, last name segment), «dependency»
 * for a dependency without metadata.
 */
export function dependencyLabel(r: IRRelationship): string {
  const meta = r.attributes?.metadata;
  const names = Array.isArray(meta) ? meta.map((m) => String(m).split('::').pop()!.replace(/^'|'$/g, '')) : [];
  return `«${names.length ? names.join(', ') : 'dependency'}»`;
}

export function buildRequirements(index: ModelIndex, opts: { groupByPackage: boolean; direction?: Direction }): DiagramGraph {
  const nodes: DNode[] = [];
  const edges: DEdge[] = [];
  const notices: string[] = [];
  const present = new Set<string>();
  const reqs = index.model.elements.filter(isRequirement);
  const groups = new Set<string>();

  const reqNode = (el: IRElement): DNode => {
    const rid = index.requirementId(el.id);
    const text = requirementText(index, el.id);
    const n = elementNode(index, el, el.id, { variant: 'requirement' });
    n.badges = [
      ...(rid ? [{ text: rid.id, tone: rid.source === 'catalog' ? ('catalog' as const) : ('id' as const) }] : []),
      ...(n.badges ?? []),
    ];
    if (text) {
      n.text = truncate(text.text, 150);
      n.textSource = text.source;
    }
    return n;
  };

  for (const el of reqs) {
    const n = reqNode(el);
    if (opts.groupByPackage && el.owningPackage) {
      n.parent = `pkg:${el.owningPackage}`;
      groups.add(el.owningPackage);
    }
    nodes.push(n);
    present.add(el.id);
  }
  for (const g of groups) {
    const pkg = index.get(g)!;
    nodes.unshift({ id: `pkg:${g}`, elementId: g, variant: 'group', group: 'package', isGroup: true,
      title: pkg.qualifiedName ?? pkg.name ?? g, stereotype: '«package»' });
  }

  const ensureNode = (id: string) => {
    if (present.has(id)) return;
    const el = index.get(id);
    if (!el) return;
    present.add(id);
    nodes.push(elementNode(index, el, id));
  };

  for (const el of reqs) {
    for (const r of index.outgoing(el.id, 'FeatureTyping')) {
      if (r.target && present.has(r.target)) {
        edges.push({ id: r.id, source: el.id, target: r.target, kind: 'typing', relationshipIds: [r.id] });
      }
    }
    for (const type of ['Subclassification', 'Subsetting', 'Redefinition'] as const) {
      for (const r of index.outgoing(el.id, type)) {
        if (r.target && present.has(r.target)) {
          edges.push({ id: r.id, source: el.id, target: r.target, kind: type === 'Redefinition' ? 'redefinition' : 'specialization',
            relationshipIds: [r.id] });
        }
      }
    }
    if (el.owner && present.has(el.owner) && isRequirement(index.get(el.owner)!)) {
      edges.push({ id: `${el.owner}->${el.id}`, source: el.owner, target: el.id, kind: 'composition', relationshipIds: [] });
    }
  }

  let satisfy = 0;
  let verify = 0;
  for (const r of index.model.relationships) {
    if (r.type !== 'Satisfy' && r.type !== 'Verify' && r.type !== 'Dependency') continue;
    const tgt = r.target;
    const src = r.source;
    const touchesReq = (tgt && present.has(tgt)) || (src && present.has(src));
    if (!touchesReq) continue;
    if (!src || !tgt || r.status !== 'resolved') {
      notices.push(`${r.type} at ${r.location.file}:${r.location.line} is not drawn: ${r.message ?? 'unresolved end'}`);
      continue;
    }
    ensureNode(src);
    ensureNode(tgt);
    if (r.type === 'Satisfy') satisfy += 1;
    if (r.type === 'Verify') verify += 1;
    const negated = r.attributes?.negated ? 'not ' : '';
    edges.push({ id: r.id, source: src, target: tgt,
      kind: r.type === 'Satisfy' ? 'satisfy' : r.type === 'Verify' ? 'verify' : 'dependency',
      label: r.type === 'Dependency' ? dependencyLabel(r) : `«${negated}${r.type.toLowerCase()}»`, relationshipIds: [r.id] });
  }

  if (!reqs.length) notices.push('The model contains no requirement definitions or usages.');
  if (reqs.length && satisfy === 0 && verify === 0) {
    notices.push('No satisfy or verify relationships are modeled — no requirement is shown as satisfied or verified.');
  }
  if (satisfy) notices.push(`${satisfy} «satisfy» edge(s): ${CLAIM_NOTE}`);
  if (verify) notices.push(`${verify} «verify» edge(s): ${PLANNED_NOTE}`);
  if (index.model.requirementCatalog) {
    notices.push(`Identifiers/text marked "catalog" come from ${index.model.requirementCatalog.label} (external data linked by element name), not from the SysML model.`);
  }
  // non-requirement nodes added for satisfy/verify ends keep their own kind
  for (const n of nodes) if (n.elementId && !n.isGroup && n.variant !== 'requirement') n.group = kindGroup(index.get(n.elementId)!.kind);
  return { nodes, edges, notices, direction: opts.direction ?? 'RIGHT' };
}
