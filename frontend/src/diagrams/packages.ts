import { kindLabel, type ModelIndex } from '../model/ModelIndex';
import type { DEdge, DNode, DiagramGraph, Direction } from './types';

const EXCLUDED_FOR_REFERENCES = new Set(['Import']);

function packageOf(index: ModelIndex, id: string): string | null {
  const el = index.get(id);
  if (!el) return null;
  return el.category === 'package' ? el.id : el.owningPackage;
}

/** Packages, nesting, explicit imports, and aggregated resolved cross-package references. */
export function buildPackages(index: ModelIndex, opts: { showReferences: boolean; direction?: Direction }): DiagramGraph {
  const nodes: DNode[] = [];
  const edges: DEdge[] = [];
  const notices: string[] = [];
  const pkgs = index.model.elements.filter((e) => e.category === 'package');
  const hasNested = new Set(pkgs.filter((p) => p.owner && index.get(p.owner)?.category === 'package').map((p) => p.owner!));

  for (const p of pkgs) {
    const parent = p.owner && index.get(p.owner)?.category === 'package' ? p.owner : undefined;
    const members = index.children(p.id).filter((c) => c.category !== 'package');
    const counts = new Map<string, number>();
    for (const m of members) counts.set(kindLabel(m), (counts.get(kindLabel(m)) ?? 0) + 1);
    const files = [p.location.file];
    nodes.push({
      id: p.id,
      elementId: p.id,
      parent,
      variant: hasNested.has(p.id) ? 'group' : 'package',
      isGroup: hasNested.has(p.id),
      group: 'package',
      stereotype: `«${p.kind === 'LibraryPackage' ? 'library package' : 'package'}»`,
      title: p.name ?? index.label(p.id),
      subtitle: files.join(', '),
      compartments: counts.size
        ? [{ title: 'members', rows: [...counts.entries()].map(([k, n]) => ({ text: `${n} × ${k}` })) }]
        : undefined,
    });
  }

  for (const r of index.model.relationships) {
    if (r.type !== 'Import') continue;
    const src = r.source;
    if (!src) continue;
    const tgtPkg = r.target ? packageOf(index, r.target) : null;
    if (!tgtPkg) {
      notices.push(`Import '${r.targetRef?.text}' in ${src} is ${r.status}: ${r.message ?? ''}`);
      continue;
    }
    edges.push({
      id: r.id, source: src, target: tgtPkg, kind: 'import',
      label: String(r.attributes?.text ?? 'import').replace(/^public /, ''),
      relationshipIds: [r.id], status: r.status,
    });
  }

  if (opts.showReferences) {
    const agg = new Map<string, { src: string; tgt: string; ids: string[]; types: Map<string, number> }>();
    for (const r of index.model.relationships) {
      if (EXCLUDED_FOR_REFERENCES.has(r.type)) continue;
      const srcEl = r.source ?? r.owner;
      const srcPkg = srcEl ? packageOf(index, srcEl) : null;
      if (!srcPkg) continue;
      if (r.status !== 'resolved' || !r.target) continue;
      for (const end of [r.target, ...(r.targetPath ?? []), ...(r.sourcePath ?? [])]) {
        const tgtPkg = packageOf(index, end);
        if (!tgtPkg || tgtPkg === srcPkg) continue;
        const key = `${srcPkg}=>${tgtPkg}`;
        const a = agg.get(key) ?? { src: srcPkg, tgt: tgtPkg, ids: [] as string[], types: new Map<string, number>() };
        if (!a.ids.includes(r.id)) {
          a.ids.push(r.id);
          a.types.set(r.type, (a.types.get(r.type) ?? 0) + 1);
        }
        agg.set(key, a);
      }
    }
    for (const [key, a] of agg) {
      const detail = [...a.types.entries()].map(([t, n]) => `${n} ${t}`).join(', ');
      edges.push({ id: `refs:${key}`, source: a.src, target: a.tgt, kind: 'reference', label: `uses: ${detail}`, relationshipIds: a.ids });
    }
  }

  // standard-library packages that the model imports or references (only those; never the whole library)
  const release = index.model.libraries?.[0]?.release;
  for (const id of new Set(edges.map((e) => e.target))) {
    if (!index.isLibrary(id)) continue;
    const p = index.get(id)!;
    nodes.push({
      id, elementId: id, variant: 'library', group: 'library',
      stereotype: '«library package»',
      title: p.name ?? id,
      subtitle: `SysML v2 standard library${release ? ` ${release}` : ''}`,
    });
  }
  return { nodes, edges, notices, direction: opts.direction ?? 'DOWN' };
}
