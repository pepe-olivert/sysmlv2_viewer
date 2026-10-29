import { kindLabel, type ModelIndex } from '../model/ModelIndex';
import { elementNode } from './common';
import type { DEdge, DNode, DiagramGraph, Direction } from './types';

const EXCLUDED_FOR_REFERENCES = new Set(['Import']);

function packageOf(index: ModelIndex, id: string): string | null {
  const el = index.get(id);
  if (!el) return null;
  return el.category === 'package' ? el.id : el.owningPackage;
}

/**
 * Packages, nesting, explicit imports, and aggregated resolved cross-package references.
 *
 * Imports may be owned by any namespace (a part definition, an action, a requirement usage, ...), not only by
 * packages, and a namespace import may import a non-package namespace. Such namespaces are drawn as their own nodes
 * inside the package that owns them, so that every import edge connects the actual importing namespace with the
 * actual imported namespace. Membership imports point at the package that owns the imported member; the edge label
 * keeps the full import text. An import that cannot be drawn is reported as a notice, never dropped silently.
 */
export function buildPackages(index: ModelIndex, opts: { showReferences: boolean; direction?: Direction }): DiagramGraph {
  const nodes: DNode[] = [];
  const edges: DEdge[] = [];
  const notices: string[] = [];
  const pkgs = index.model.elements.filter((e) => e.category === 'package');
  const imports = index.model.relationships.filter((r) => r.type === 'Import');

  // non-package namespaces that own an import, or are the imported namespace of a namespace import (model only)
  const namespaceIds = new Set<string>();
  const importTarget = new Map<string, string>(); // import relationship id -> drawn target element id
  for (const r of imports) {
    if (r.source && index.get(r.source) && index.get(r.source)!.category !== 'package') namespaceIds.add(r.source);
    if (!r.target) continue;
    const t = index.get(r.target);
    if (!t) continue;
    const namespaceImport = r.attributes?.importKind === 'namespace';
    if (t.category === 'package') importTarget.set(r.id, t.id);
    else if (namespaceImport && !index.isLibrary(t.id)) {
      namespaceIds.add(t.id);
      importTarget.set(r.id, t.id);
    } else {
      const tp = packageOf(index, t.id);
      if (tp) importTarget.set(r.id, tp);
    }
  }
  // namespace nodes nest in their owning package (or at the root when the namespace is not inside a package)
  const nsParent = (id: string) => index.get(id)?.owningPackage ?? undefined;
  const hasNested = new Set<string>([
    ...pkgs.filter((p) => p.owner && index.get(p.owner)?.category === 'package').map((p) => p.owner!),
    ...[...namespaceIds].map(nsParent).filter((x): x is string => !!x),
  ]);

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
  for (const id of namespaceIds) {
    const el = index.get(id)!;
    const parent = nsParent(id);
    nodes.push(elementNode(index, el, id, { parent: parent && hasNested.has(parent) ? parent : undefined }));
  }
  const present = new Set(nodes.map((n) => n.id));

  for (const r of imports) {
    const src = r.source;
    const tgt = importTarget.get(r.id);
    if (!src || !tgt) {
      notices.push(`Import '${r.targetRef?.text}' in ${src ?? r.owner ?? '?'} is ${r.status}: ${r.message ?? ''}`);
      continue;
    }
    if (!present.has(src)) {
      notices.push(`Import '${r.targetRef?.text}' in ${src} is not drawn: the importing namespace is not in this view`);
      continue;
    }
    edges.push({
      id: r.id, source: src, target: tgt, kind: 'import',
      label: String(r.attributes?.text ?? 'import').replace(/^public /, ''),
      relationshipIds: [r.id], status: r.status,
    });
  }

  if (opts.showReferences) {
    const agg = new Map<string, { src: string; tgt: string; ids: string[]; types: Map<string, number> }>();
    for (const r of index.model.relationships) {
      if (EXCLUDED_FOR_REFERENCES.has(r.type)) continue;
      // the referencing side is the model element; a relationship whose source is an inherited library feature
      // (e.g. 'first start then x;' -> Actions::Action::start) is attributed to its owner in the model
      const srcEl = r.source && !index.isLibrary(r.source) ? r.source : r.owner;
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
  for (const id of new Set(edges.flatMap((e) => [e.source, e.target]))) {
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
