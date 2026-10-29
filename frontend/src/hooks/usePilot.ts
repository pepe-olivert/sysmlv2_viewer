import { useCallback, useEffect, useRef, useState } from 'react';
import type { PilotState } from '../model/types';

export interface PilotStatus {
  state: PilotState | null;
  /** the validation service could not be reached (never shown as a validation result) */
  error: string | null;
  rerun(): void;
}

const POLL_MS = 2000;

/** Official Pilot validation of the loaded model: fetched again for every new model, polled while a run is going on. */
export function usePilot(loader: (refresh: boolean) => Promise<PilotState>, modelKey: unknown, pollMs = POLL_MS): PilotStatus {
  const [state, setState] = useState<PilotState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<number | null>(null);
  const alive = useRef(true);

  const load = useCallback(
    async (refresh: boolean) => {
      if (timer.current !== null) window.clearTimeout(timer.current);
      timer.current = null;
      try {
        const s = await loader(refresh);
        if (!alive.current) return;
        setState(s);
        setError(null);
        if (s.state === 'running' || !s.current) timer.current = window.setTimeout(() => void load(false), pollMs);
      } catch (e) {
        if (!alive.current) return;
        setError(e instanceof Error ? e.message : String(e));
        timer.current = window.setTimeout(() => void load(false), pollMs * 2);
      }
    },
    [loader, pollMs],
  );

  useEffect(() => {
    alive.current = true;
    void load(false);
    return () => {
      alive.current = false;
      if (timer.current !== null) window.clearTimeout(timer.current);
    };
  }, [load, modelKey]);

  const rerun = useCallback(() => void load(true), [load]);
  return { state, error, rerun };
}
