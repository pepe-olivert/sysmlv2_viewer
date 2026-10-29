import { render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { pilotLabel } from '../src/components/DiagnosticsPanel';
import { usePilot } from '../src/hooks/usePilot';
import type { PilotState } from '../src/model/types';

function Probe({ loader }: { loader: (refresh: boolean) => Promise<PilotState> }) {
  const pilot = usePilot(loader, 'model', 10);
  return <span data-testid="label">{pilotLabel(pilot).text}</span>;
}

const state = (s: Partial<PilotState>): PilotState => ({
  engine: 'pilot', state: 'done', current: true, stale: false, startedAt: null, finishedAt: null, result: null, ...s,
});

describe('usePilot', () => {
  it('polls while the official validation runs and stops when it is done', async () => {
    const answers = [
      state({ state: 'running', current: false }),
      state({ state: 'running', current: false }),
      state({ result: { tool: 'pilot', status: 'INVALID', reason: '2 error(s)' } }),
    ];
    const loader = vi.fn(async () => answers[Math.min(loader.mock.calls.length - 1, answers.length - 1)]);
    render(<Probe loader={loader} />);
    expect(screen.getByTestId('label').textContent).toBe('running…');
    await waitFor(() => expect(screen.getByTestId('label').textContent).toBe('INVALID'));
    const calls = loader.mock.calls.length;
    expect(calls).toBe(3);
    await new Promise((r) => setTimeout(r, 60));
    expect(loader.mock.calls.length).toBe(calls); // no polling once the result is current
  });

  it('reports an unreachable validation service, never a result', async () => {
    const loader = vi.fn(async (): Promise<PilotState> => {
      throw new Error('Validation service error (502)');
    });
    render(<Probe loader={loader} />);
    await waitFor(() => expect(screen.getByTestId('label').textContent).toBe('unreachable'));
  });
});
