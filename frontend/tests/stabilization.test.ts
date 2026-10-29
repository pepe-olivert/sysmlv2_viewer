// Regression tests of stabilization S1: hierarchy-crossing edges in every diagram family that crashed ELK on the
// official examples, imports owned by namespaces that are not packages, and start/done pseudo nodes.
import { describe, expect, it } from 'vitest';
import { buildBehavior } from '../src/diagrams/behavior';
import { buildConnections } from '../src/diagrams/connections';
import { buildPackages } from '../src/diagrams/packages';
import type { DiagramGraph } from '../src/diagrams/types';
import { layoutDiagram } from '../src/layouts/elk';
import { crossHierarchy } from './helpers';

const P = 'CrossHierarchy';

/** Lays the graph out and checks that every node and every edge (with its id) survives with finite geometry. */
async function layoutKeepsEverything(g: DiagramGraph) {
  const res = await layoutDiagram(g);
  expect(res.nodes.map((n) => n.id).sort()).toEqual(g.nodes.map((n) => n.id).sort());
  expect(res.edges.map((e) => e.id).sort()).toEqual(g.edges.map((e) => e.id).sort());
  for (const n of res.nodes) expect(Number.isFinite(n.position.x) && Number.isFinite(n.position.y)).toBe(true);
  for (const e of res.edges) {
    expect(e.data!.points.length).toBeGreaterThanOrEqual(2);
    for (const p of e.data!.points) expect(Number.isFinite(p.x) && Number.isFinite(p.y)).toBe(true);
  }
  return res;
}

const ancestors = (g: DiagramGraph, id: string) => {
  const parent = new Map(g.nodes.map((n) => [n.id, n.parent]));
  const out: string[] = [];
  for (let p = parent.get(id); p; p = parent.get(p)) out.push(p);
  return out;
};

describe('ELK layout of hierarchy-crossing edges (minimal graphs of the official failures)', () => {
  const node = (id: string, parent?: string, extra: Partial<DiagramGraph['nodes'][number]> = {}) =>
    ({ id, parent, variant: 'usage' as const, group: 'part' as const, title: id, ...extra });
  const edge = (id: string, source: string, target: string, extra: Partial<DiagramGraph['edges'][number]> = {}) =>
    ({ id, source, target, kind: 'reference' as const, relationshipIds: [id], ...extra });

  it('edge from a group to its own descendant (Packages: dependency to a nested package)', async () => {
    await layoutKeepsEverything({ direction: 'DOWN', notices: [], nodes: [node('G', undefined, { isGroup: true }), node('C', 'G')],
      edges: [edge('e', 'G', 'C')] });
  });

  it('edge from a root node into a nested group (Behavior: start pseudo node at the root)', async () => {
    await layoutKeepsEverything({ direction: 'RIGHT', notices: [], nodes: [node('S'), node('G', undefined, { isGroup: true }), node('A', 'G'), node('B', 'G')],
      edges: [edge('e1', 'S', 'A'), edge('e2', 'A', 'B')] });
  });

  it('edge from a boundary port of a group to its children (Connections: delegation binding)', async () => {
    await layoutKeepsEverything({ direction: 'RIGHT', notices: [], nodes: [
      node('G', undefined, { isGroup: true, variant: 'context', ports: [{ id: 'G.p', elementId: 'p', label: 'p', side: 'WEST' }] }),
      node('C1', 'G'), node('C2', 'G')],
    edges: [edge('e1', 'G', 'C1', { sourcePort: 'G.p', kind: 'binding' }), edge('e2', 'G', 'C2', { sourcePort: 'G.p', kind: 'binding' })] });
  });
});

describe('cross-hierarchy fixture: every diagram family lays out with all edges', () => {
  it('Connections: binding from the context boundary port to a nested part port is kept and laid out', async () => {
    const ix = crossHierarchy();
    const g = buildConnections(ix, `${P}::Structure::vehicle`);
    const binding = g.edges.find((e) => e.kind === 'binding')!;
    expect(binding.source).toBe(`ctx:${P}::Structure::vehicle`);
    expect(binding.sourcePort).toBe(`ctx:${P}::Structure::vehicle::${P}::Structure::vehicle::fuelTankPort`);
    expect(ancestors(g, binding.target)).toContain(binding.source); // crosses the hierarchy
    expect(g.edges.map((e) => e.kind).sort()).toEqual(['binding', 'connection']);
    await layoutKeepsEverything(g);
  });

  it('Behavior: start/done of an action or state are pseudo nodes of that action or state', async () => {
    const ix = crossHierarchy();
    const g = buildBehavior(ix);
    const op = `${P}::Behavior::VehicleStates::operational`;
    const take = `${P}::Behavior::takePicture`;
    const byId = new Map(g.nodes.map((n) => [n.id, n]));
    expect(byId.get(`start:${op}`)).toMatchObject({ variant: 'pseudo', parent: op, title: 'start' });
    expect(byId.get(`start:${take}`)).toMatchObject({ variant: 'pseudo', parent: take });
    expect(byId.get(`done:${take}`)).toMatchObject({ variant: 'pseudo', parent: take, title: 'done' });
    const pairs = g.edges.map((e) => `${e.source} -> ${e.target}`);
    expect(pairs).toContain(`start:${op} -> ${op}::off`);
    expect(pairs).toContain(`initial:${take} -> start:${take}`);
    expect(pairs).toContain(`start:${take} -> ${take}::focus`);
    expect(pairs).toContain(`${take}::shoot -> done:${take}`);
    expect(pairs).toContain(`${op}::off -> ${op}::on`);
    // every succession and transition of the model is drawn, none is skipped
    const modeled = ix.model.relationships.filter((r) => ['Succession', 'Transition', 'InitialSuccession'].includes(r.type));
    expect(g.edges.filter((e) => e.kind !== 'perform').map((e) => e.id).sort()).toEqual(modeled.map((r) => r.id).sort());
    // plus the perform reference of Camera, drawn into the performed action group
    expect(g.edges.filter((e) => e.kind === 'perform').map((e) => e.target)).toEqual([take]);
    expect(g.notices).toEqual([]);
    await layoutKeepsEverything(g);
  });

  it('Packages: dependency and import from a package to its own nested package', async () => {
    const g = buildPackages(crossHierarchy(), { showReferences: true });
    const nested = `${P}::Nested`;
    const imp = g.edges.find((e) => e.kind === 'import' && e.source === nested)!;
    expect(imp.target).toBe(`${nested}::Inner`);
    expect(ancestors(g, imp.target)).toContain(nested);
    expect(g.edges.some((e) => e.kind === 'reference' && e.source === nested && e.target === `${nested}::Inner`)).toBe(true);
    await layoutKeepsEverything(g);
    await layoutKeepsEverything(buildPackages(crossHierarchy(), { showReferences: false }));
  });
});

describe('Packages view keeps every import', () => {
  it('draws an import owned by a part definition from that definition, nested in its package', () => {
    const ix = crossHierarchy();
    const g = buildPackages(ix, { showReferences: false });
    const camera = `${P}::Definitions::Camera`;
    const node = g.nodes.find((n) => n.id === camera)!;
    expect(node).toMatchObject({ elementId: camera, parent: `${P}::Definitions`, stereotype: '«part def»' });
    expect(g.nodes.find((n) => n.id === `${P}::Definitions`)!.isGroup).toBe(true);
    const imp = g.edges.find((e) => e.source === camera)!;
    expect(imp).toMatchObject({ kind: 'import', target: `${P}::Behavior`, label: 'private import Behavior::*' });
  });

  it('keeps visibility and the alias name as written', () => {
    const g = buildPackages(crossHierarchy(), { showReferences: false });
    const labels = g.edges.filter((e) => e.source === `${P}::Structure`).map((e) => e.label).sort();
    // public is the default and is not repeated; private stays visible; the alias is shown as imported
    expect(labels).toEqual(['import Definitions::*', 'private import Aliases::Cam']);
  });

  it('every Import relationship becomes an edge or a notice, never nothing', () => {
    for (const ix of [crossHierarchy()]) {
      const g = buildPackages(ix, { showReferences: true });
      const drawn = new Set(g.edges.flatMap((e) => e.relationshipIds));
      for (const r of ix.model.relationships.filter((x) => x.type === 'Import')) {
        expect(drawn.has(r.id) || g.notices.some((n) => n.includes(r.targetRef?.text ?? '\u0000'))).toBe(true);
      }
      // every edge end is a node of the diagram (no dangling import edge)
      const ids = new Set(g.nodes.map((n) => n.id));
      for (const e of g.edges) expect(ids.has(e.source) && ids.has(e.target)).toBe(true);
    }
  });
});
