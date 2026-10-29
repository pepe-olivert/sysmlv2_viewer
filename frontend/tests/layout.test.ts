import { describe, expect, it } from 'vitest';
import { buildBehavior } from '../src/diagrams/behavior';
import { buildConnections } from '../src/diagrams/connections';
import { buildPackages } from '../src/diagrams/packages';
import { buildRequirements } from '../src/diagrams/requirements';
import { buildStructure, DEFAULT_STRUCTURE_OPTIONS } from '../src/diagrams/structure';
import type { DiagramGraph } from '../src/diagrams/types';
import { layoutDiagram } from '../src/layouts/elk';
import { example, multi } from './helpers';

function absolute(nodes: Awaited<ReturnType<typeof layoutDiagram>>['nodes']) {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const abs = (id: string): { x: number; y: number } => {
    const n = byId.get(id)!;
    const p = n.parentId ? abs(n.parentId) : { x: 0, y: 0 };
    return { x: p.x + n.position.x, y: p.y + n.position.y };
  };
  return abs;
}

async function check(g: DiagramGraph) {
  const res = await layoutDiagram(g);
  expect(res.nodes).toHaveLength(g.nodes.length);
  expect(res.edges).toHaveLength(g.edges.length);
  for (const n of res.nodes) {
    expect(Number.isFinite(n.position.x) && Number.isFinite(n.position.y)).toBe(true);
    expect(n.data.width).toBeGreaterThan(0);
  }
  // parents precede children (React Flow requirement)
  const seen = new Set<string>();
  for (const n of res.nodes) {
    if (n.parentId) expect(seen.has(n.parentId)).toBe(true);
    seen.add(n.id);
  }
  // orthogonal routing: every segment is horizontal or vertical
  for (const e of res.edges) {
    expect(e.data!.points.length).toBeGreaterThanOrEqual(2);
    for (let i = 1; i < e.data!.points.length; i++) {
      const a = e.data!.points[i - 1];
      const b = e.data!.points[i];
      expect(Math.abs(a.x - b.x) < 0.5 || Math.abs(a.y - b.y) < 0.5).toBe(true);
    }
  }
  return res;
}

describe('ELK auto-layout', () => {
  it('lays out the example structure tree without overlapping siblings', async () => {
    const g = buildStructure(example(), { ...DEFAULT_STRUCTURE_OPTIONS, rootId: 'StationSystem::station', defaultDepth: 1, direction: 'RIGHT' });
    const res = await check(g);
    const boxes = res.nodes.map((n) => ({ x: n.position.x, y: n.position.y, w: n.data.width, h: n.data.height }));
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i];
        const b = boxes[j];
        const overlap = a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
        expect(overlap).toBe(false);
      }
    }
  });

  it('routes connection edges from port to port inside the context', async () => {
    const res = await check(buildConnections(example(), 'StationSystem::station'));
    const abs = absolute(res.nodes);
    for (const e of res.edges) {
      const src = res.nodes.find((n) => n.id === e.source)!;
      const port = src.data.ports.find((p) => p.id === e.sourceHandle)!;
      const origin = abs(src.id);
      const start = e.data!.points[0];
      // edge starts on the source port box (ports are 10x10)
      expect(start.x).toBeGreaterThanOrEqual(origin.x + port.x - 1);
      expect(start.x).toBeLessThanOrEqual(origin.x + port.x + 11);
      expect(start.y).toBeGreaterThanOrEqual(origin.y + port.y - 1);
      expect(start.y).toBeLessThanOrEqual(origin.y + port.y + 11);
    }
    expect(res.nodes.find((n) => n.id === 'ctx:StationSystem::station')!.type).toBe('container');
  });

  it('lays out requirements, behavior and packages (including cross-hierarchy edges)', async () => {
    await check(buildRequirements(example(), { groupByPackage: true }));
    await check(buildRequirements(example(), { groupByPackage: false }));
    await check(buildBehavior(example()));
    await check(buildBehavior(multi()));
    await check(buildPackages(example(), { showReferences: true }));
  });

  it('is deterministic', async () => {
    const g = buildConnections(example(), 'StationSystem::station');
    const a = await layoutDiagram(g);
    const b = await layoutDiagram(g);
    expect(a.nodes.map((n) => n.position)).toEqual(b.nodes.map((n) => n.position));
  });
});
