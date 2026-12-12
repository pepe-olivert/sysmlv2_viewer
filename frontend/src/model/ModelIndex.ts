import type { CatalogEntry, IRDiagnostic, IRElement, IRModel, IRRelationship } from './types';

/** Coarse element groups used for icons, colors and explorer filters. */
export type KindGroup =
  | 'package'
  | 'part'
  | 'port'
  | 'item'
  | 'attribute'
  | 'interface'
  | 'connection'
  | 'requirement'
  | 'action'
  | 'state'
  | 'constraint'
  | 'case'
  | 'view'
  | 'other';

export const KIND_GROUPS: { key: KindGroup; label: string }[] = [
  { key: 'package', label: 'Packages' },
  { key: 'part', label: 'Parts' },
  { key: 'port', label: 'Ports' },
  { key: 'item', label: 'Items' },
  { key: 'attribute', label: 'Attributes' },
  { key: 'interface', label: 'Interfaces' },
  { key: 'connection', label: 'Connections' },
  { key: 'requirement', label: 'Requirements' },
  { key: 'action', label: 'Actions' },
  { key: 'state', label: 'States' },
  { key: 'constraint', label: 'Constraints' },
  { key: 'case', label: 'Cases' },
  { key: 'view', label: 'Views' },
  { key: 'other', label: 'Other' },
];

export function kindGroup(kind: string): KindGroup {
  if (kind === 'Package' || kind === 'LibraryPackage') return 'package';
  if (kind.startsWith('Part') || kind === 'ActorUsage' || kind === 'StakeholderUsage') return 'part';
  if (kind.startsWith('Port')) return 'port';
  if (kind.startsWith('Item')) return 'item';
  if (kind.startsWith('Attribute') || kind.startsWith('Enumeration') || kind === 'EnumeratedValue') return 'attribute';
  if (kind.startsWith('Interface')) return 'interface';
  if (/Connection|Binding|Succession|Allocation|Message|Flow/.test(kind)) return 'connection';
  if (/Requirement|Concern|Satisfy|Viewpoint/.test(kind)) return 'requirement';
  if (/^(View|Rendering)(Usage|Definition)$/.test(kind)) return 'view';
  if (/Action|Perform|Calculation|Node$/.test(kind)) return 'action';
  if (/State|Transition|Exhibit/.test(kind)) return 'state';
  if (/Constraint/.test(kind)) return 'constraint';
  if (/Case/.test(kind)) return 'case';
  return 'other';
}

/** "PartUsage" -> "part", "RequirementDefinition" -> "requirement def". */
export function kindLabel(el: IRElement): string {
  if (el.keyword) return el.keyword;
  return el.kind
    .replace(/Definition$/, ' def')
    .replace(/Usage$/, '')
    .replace(/([a-z])([A-Z])/g, '$1 $2')
    .toLowerCase()
    .trim();
}

export const CONNECTOR_REL_TYPES = new Set([
  'Connection', 'Interface', 'Flow', 'SuccessionFlow', 'Message', 'Binding', 'Allocation', 'ConnectorEnd',
]);

export class ModelIndex {
  readonly model: IRModel;
  readonly byId = new Map<string, IRElement>();
  readonly relById = new Map<string, IRRelationship>();
  private readonly bySource = new Map<string, IRRelationship[]>();
  private readonly byTarget = new Map<string, IRRelationship[]>();
  private readonly byOwner = new Map<string, IRRelationship[]>();
  readonly catalogByElement = new Map<string, CatalogEntry>();
  readonly diagnosticsByElement = new Map<string, IRDiagnostic[]>();
  readonly roots: IRElement[];
  /** referenced standard-library elements: resolvable by id, but never part of model trees or diagrams */
  readonly libraryIds = new Set<string>();

  constructor(model: IRModel) {
    this.model = model;
    for (const e of model.elements) this.byId.set(e.id, e);
    for (const le of model.libraryElements ?? []) {
      if (this.byId.has(le.id)) continue;
      this.libraryIds.add(le.id);
      this.byId.set(le.id, {
        ...le,
        keyword: le.keyword ?? undefined,
        ownedElements: [],
        relationships: [],
        owningPackage: null,
        resolution: 'n/a',
        derived: le.generals ? { generals: le.generals } : undefined,
      });
    }
    for (const id of this.libraryIds) {
      const el = this.byId.get(id)!;
      let cur = el.owner ? this.byId.get(el.owner) : undefined;
      while (cur && cur.category !== 'package') cur = cur.owner ? this.byId.get(cur.owner) : undefined;
      el.owningPackage = cur?.id ?? null;
    }
    for (const r of model.relationships) {
      this.relById.set(r.id, r);
      if (r.source) push(this.bySource, r.source, r);
      if (r.target) push(this.byTarget, r.target, r);
      if (r.owner) push(this.byOwner, r.owner, r);
    }
    for (const c of model.requirementCatalog?.entries ?? []) {
      if (c.elementId) this.catalogByElement.set(c.elementId, c);
    }
    for (const d of model.diagnostics) {
      if (d.elementId) push(this.diagnosticsByElement, d.elementId, d);
    }
    this.roots = model.elements.filter((e) => e.owner === null);
  }

  isLibrary(id: string | null | undefined): boolean {
    return !!id && this.libraryIds.has(id);
  }

  get(id: string | null | undefined): IRElement | undefined {
    return id ? this.byId.get(id) : undefined;
  }

  children(id: string): IRElement[] {
    return (this.byId.get(id)?.ownedElements ?? []).map((c) => this.byId.get(c)!).filter(Boolean);
  }

  outgoing(id: string, type?: string): IRRelationship[] {
    const list = this.bySource.get(id) ?? [];
    return type ? list.filter((r) => r.type === type) : list;
  }

  incoming(id: string, type?: string): IRRelationship[] {
    const list = this.byTarget.get(id) ?? [];
    return type ? list.filter((r) => r.type === type) : list;
  }

  ownedRelationships(id: string): IRRelationship[] {
    return this.byOwner.get(id) ?? [];
  }

  /** Relationships where the element is source, target or owner (deduplicated). */
  related(id: string): IRRelationship[] {
    const seen = new Set<string>();
    const out: IRRelationship[] = [];
    for (const r of [...(this.bySource.get(id) ?? []), ...(this.byTarget.get(id) ?? []), ...(this.byOwner.get(id) ?? [])]) {
      if (!seen.has(r.id)) {
        seen.add(r.id);
        out.push(r);
      }
    }
    return out;
  }

  /** Owned + inherited features (excluding redefined / hidden ones) as computed by the backend. */
  effectiveFeatures(id: string): { el: IRElement; inheritedFrom?: string }[] {
    const el = this.byId.get(id);
    const feats = el?.derived?.effectiveFeatures;
    if (!feats) return this.children(id).filter((c) => c.category === 'usage').map((c) => ({ el: c }));
    return feats
      .map((f) => ({ el: this.byId.get(f.id)!, inheritedFrom: f.inheritedFrom }))
      .filter((f) => f.el);
  }

  /** Definitions typing a usage (directly or via subsetting / redefinition). */
  types(id: string): IRElement[] {
    const el = this.byId.get(id);
    const ids = el?.derived?.effectiveTypes ?? el?.derived?.typedBy ?? [];
    return ids.map((t) => this.byId.get(t)!).filter(Boolean);
  }

  typeLabel(id: string): string | null {
    const el = this.byId.get(id);
    if (!el) return null;
    const direct = this.outgoing(id, 'FeatureTyping');
    if (direct.length) {
      return direct
        .map((r) => (r.targetRef?.conjugated ? '~' : '') + (this.byId.get(r.target ?? '')?.name ?? r.targetRef?.text ?? '?'))
        .join(', ');
    }
    const types = this.types(id);
    return types.length ? types.map((t) => t.name).join(', ') : null;
  }

  /** Display label; anonymous elements are described by their explicit relationships. */
  label(id: string): string {
    const el = this.byId.get(id);
    if (!el) return id;
    if (el.name) return el.name;
    const rels = this.ownedRelationships(id);
    const conn = rels.find((r) => CONNECTOR_REL_TYPES.has(r.type) && r.type !== 'ConnectorEnd');
    if (conn) return `${conn.sourceRef?.text ?? '?'} → ${conn.targetRef?.text ?? '?'}`;
    const ends = el.details?.ends as { ref: string }[] | undefined;
    if (ends?.length) return ends.map((e) => e.ref).join(', ');
    const ref = rels.find((r) => r.type === 'ReferenceSubsetting' || r.type === 'Satisfy' || r.type === 'Verify');
    if (ref?.targetRef) return `${el.keyword ?? ''} ${ref.targetRef.text}`.trim();
    return `(${kindLabel(el)})`;
  }

  /** Map redefined feature id -> redefining feature id among the given features (transitively). */
  redefinitionMap(featureIds: string[]): Map<string, string> {
    const map = new Map<string, string>();
    for (const fid of featureIds) {
      const stack = [fid];
      const seen = new Set<string>();
      while (stack.length) {
        const cur = stack.pop()!;
        if (seen.has(cur)) continue;
        seen.add(cur);
        for (const r of this.outgoing(cur, 'Redefinition')) {
          if (r.target) {
            map.set(r.target, fid);
            stack.push(r.target);
          }
        }
      }
    }
    return map;
  }

  ancestors(id: string): IRElement[] {
    const out: IRElement[] = [];
    let cur = this.byId.get(id)?.owner;
    while (cur) {
      const el = this.byId.get(cur);
      if (!el) break;
      out.unshift(el);
      cur = el.owner;
    }
    return out;
  }

  /** Part definitions / usages that can serve as structure roots. */
  structureRoots(): IRElement[] {
    const roots = this.model.summary.systemRoots.map((r) => this.byId.get(r)!).filter(Boolean);
    const defs = this.model.elements.filter((e) => e.kind === 'PartDefinition');
    return [...roots, ...defs];
  }

  requirementId(id: string): { id: string; source: 'shortName' | 'catalog' } | null {
    const el = this.byId.get(id);
    if (!el) return null;
    if (el.shortName) return { id: el.shortName, source: 'shortName' };
    const cat = this.catalogByElement.get(id);
    if (cat?.externalId) return { id: String(cat.externalId), source: 'catalog' };
    // usages inherit the identifier of their requirement definition
    for (const t of this.types(id)) {
      const tid = this.requirementId(t.id);
      if (tid) return tid;
    }
    return null;
  }

  search(query: string): IRElement[] {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    return this.model.elements.filter(
      (e) => (e.name ?? '').toLowerCase().includes(q) || (e.shortName ?? '').toLowerCase().includes(q) || (e.qualifiedName ?? '').toLowerCase().includes(q),
    );
  }
}

function push<K, V>(m: Map<K, V[]>, k: K, v: V) {
  const list = m.get(k);
  if (list) list.push(v);
  else m.set(k, [v]);
}
