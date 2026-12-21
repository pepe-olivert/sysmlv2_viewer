import { act, render, renderHook, screen } from '@testing-library/react';
import { ReactFlowProvider } from '@xyflow/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { DiagramCanvas } from '../src/components/DiagramCanvas';
import { SourceViewer } from '../src/components/SourceViewer';
import { useModel } from '../src/hooks/useModel';
import type { IRModel, SourceLocation } from '../src/model/types';
import { exampleModel, multiModel } from './helpers';

const older = exampleModel();
const newer = multiModel();

const api = vi.hoisted(() => ({ fetchSource: vi.fn<(file: string) => Promise<string>>() }));
vi.mock('../src/model/api', async (importOriginal) => ({ ...(await importOriginal<object>()), fetchSource: api.fetchSource }));

const rf = vi.hoisted(() => ({ fitView: vi.fn() }));
vi.mock('@xyflow/react', async (importOriginal) => {
  const orig = await importOriginal<typeof import('@xyflow/react')>();
  return { ...orig, useReactFlow: () => ({ ...orig.useReactFlow(), fitView: rf.fitView }) };
});

function deferred<T>() {
  let resolve!: (v: T) => void;
  let reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe('useModel', () => {
  it('never lets the answer of an earlier request replace a later one', async () => {
    const first = deferred<IRModel>();
    const second = deferred<IRModel>();
    const loader = vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
    const { result } = renderHook(() => useModel(loader));
    let reloaded!: Promise<IRModel | null>;
    act(() => {
      reloaded = result.current.reload(true);
    });
    await act(async () => second.resolve(newer));
    expect(result.current.model).toBe(newer);
    expect(result.current.loading).toBe(false);
    await act(async () => first.resolve(older)); // the slow first answer arrives last
    expect(result.current.model).toBe(newer);
    expect(await reloaded).toBe(newer);
  });

  it('does not report the failure of a request that a later one replaced', async () => {
    const first = deferred<IRModel>();
    const second = deferred<IRModel>();
    const loader = vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise);
    const { result } = renderHook(() => useModel(loader));
    act(() => {
      void result.current.reload(true);
    });
    await act(async () => second.resolve(newer));
    await act(async () => first.reject(new Error('timed out')));
    expect(result.current.error).toBeNull();
    expect(result.current.model).toBe(newer);
  });
});

describe('SourceViewer', () => {
  afterEach(() => api.fetchSource.mockReset());

  it('shows the file asked for last, even when an earlier file arrives later', async () => {
    const a = deferred<string>();
    const b = deferred<string>();
    api.fetchSource.mockImplementation((file) => (file === 'a.sysml' ? a.promise : b.promise));
    const loc = (file: string): SourceLocation => ({ file, line: 1, column: 1, endLine: 1, endColumn: 1 });
    const { rerender } = render(<SourceViewer loc={loc('a.sysml')} onClose={() => {}} onCopy={() => {}} />);
    rerender(<SourceViewer loc={loc('b.sysml')} onClose={() => {}} onCopy={() => {}} />);
    await act(async () => b.resolve('package FromB;'));
    await act(async () => a.resolve('package FromA;'));
    expect(screen.getByText('package FromB;')).toBeTruthy();
    expect(screen.queryByText('package FromA;')).toBeNull();
  });
});

describe('DiagramCanvas', () => {
  const observers: { cb: ResizeObserverCallback; target?: Element }[] = [];
  class ControlledResizeObserver {
    entry: { cb: ResizeObserverCallback; target?: Element };
    constructor(cb: ResizeObserverCallback) {
      this.entry = { cb };
      observers.push(this.entry);
    }
    observe(target: Element) {
      this.entry.target = target;
    }
    unobserve() {}
    disconnect() {}
  }

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
    observers.length = 0;
    rf.fitView.mockReset();
  });

  function renderCanvas() {
    vi.stubGlobal('ResizeObserver', ControlledResizeObserver);
    vi.useFakeTimers();
    const view = render(
      <ReactFlowProvider>
        <DiagramCanvas graph={null} selectedId={null} selectedNodeId={null} relatedRelIds={new Set()} highlightRelated={false}
          searchQuery="" onSelect={() => {}} onOpen={() => {}} onToggle={() => {}} />
      </ReactFlowProvider>,
    );
    const canvas = view.container.querySelector<HTMLDivElement>('.canvas')!;
    const observer = observers.find((o) => o.target === canvas)!;
    const resize = (w: number, h: number) => {
      Object.defineProperty(canvas, 'clientWidth', { configurable: true, value: w });
      Object.defineProperty(canvas, 'clientHeight', { configurable: true, value: h });
      act(() => {
        observer.cb([], observer as unknown as ResizeObserver);
        vi.advanceTimersByTime(200);
      });
    };
    return { resize };
  }

  it('fits the diagram again when its area gets another size', async () => {
    const { resize } = renderCanvas();
    resize(800, 600); // the first size is where the layout already fitted the diagram
    expect(rf.fitView).not.toHaveBeenCalled();
    resize(800, 600);
    expect(rf.fitView).not.toHaveBeenCalled();
    resize(500, 600);
    expect(rf.fitView).toHaveBeenCalledTimes(1);
  });
});
