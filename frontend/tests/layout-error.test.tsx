// Stale diagrams (S1): when the layout of a new graph fails, the canvas must show an explicit error state instead of
// the previous graph's nodes, and the exception must be reported, not swallowed.
import { act, render, screen, waitFor } from '@testing-library/react';
import { ReactFlowProvider } from '@xyflow/react';
import { describe, expect, it, vi } from 'vitest';
import type { DiagramGraph } from '../src/diagrams/types';

const failing = new Set<DiagramGraph>();
vi.mock('../src/layouts/elk', async (importOriginal) => {
  const original = await importOriginal<typeof import('../src/layouts/elk')>();
  return {
    ...original,
    layoutDiagram: (g: DiagramGraph) =>
      failing.has(g) ? Promise.reject(new TypeError("Cannot read properties of undefined (reading 'a')")) : original.layoutDiagram(g),
  };
});

const { DiagramCanvas } = await import('../src/components/DiagramCanvas');

const graph = (prefix: string): DiagramGraph => ({
  direction: 'RIGHT',
  notices: [],
  nodes: [
    { id: `${prefix}1`, elementId: `${prefix}1`, variant: 'usage', group: 'part', title: `${prefix} one` },
    { id: `${prefix}2`, elementId: `${prefix}2`, variant: 'usage', group: 'part', title: `${prefix} two` },
  ],
  edges: [{ id: `${prefix}e`, source: `${prefix}1`, target: `${prefix}2`, kind: 'connection', relationshipIds: [] }],
});

function canvas(g: DiagramGraph | null) {
  return (
    <ReactFlowProvider>
      <div style={{ width: 800, height: 600 }}>
        <DiagramCanvas graph={g} selectedId={null} relatedRelIds={new Set()} highlightRelated={false} searchQuery=""
          onSelect={() => {}} onOpen={() => {}} onToggle={() => {}} />
      </div>
    </ReactFlowProvider>
  );
}

describe('DiagramCanvas layout failure', () => {
  it('replaces the previous diagram with an explicit error state and reports the exception', async () => {
    const errors = vi.spyOn(console, 'error').mockImplementation(() => {});
    const first = graph('A');
    const { rerender } = render(canvas(first));
    await waitFor(() => expect(screen.getByTestId('node-A1')).toBeTruthy());

    const second = graph('B');
    failing.add(second);
    await act(async () => rerender(canvas(second)));
    const alert = await screen.findByTestId('layout-error');
    expect(alert.getAttribute('role')).toBe('alert');
    expect(alert.textContent).toContain("Layout failed: TypeError: Cannot read properties of undefined (reading 'a')");
    expect(alert.textContent).toContain('2 nodes, 1 edges');
    // the nodes of the previous view are gone, none of the failed view is invented
    expect(screen.queryByTestId('node-A1')).toBeNull();
    expect(document.querySelectorAll('.react-flow__node')).toHaveLength(0);
    expect(errors).toHaveBeenCalledWith('Diagram layout failed', expect.any(TypeError));

    // a later successful layout clears the error state
    const third = graph('C');
    await act(async () => rerender(canvas(third)));
    await waitFor(() => expect(screen.getByTestId('node-C1')).toBeTruthy());
    expect(screen.queryByTestId('layout-error')).toBeNull();
    errors.mockRestore();
  });
});
