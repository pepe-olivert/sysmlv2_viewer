import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { fetchModel } from '../model/api';
import { ModelIndex } from '../model/ModelIndex';
import type { IRModel } from '../model/types';

export interface ModelState {
  model: IRModel | null;
  index: ModelIndex | null;
  loading: boolean;
  error: string | null;
  reload(refresh?: boolean): Promise<IRModel | null>;
}

export function useModel(loader: (refresh: boolean) => Promise<IRModel> = fetchModel): ModelState {
  const [model, setModel] = useState<IRModel | null>(null);
  const generation = useRef(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(
    async (refresh = false) => {
      const mine = ++generation.current; // an answer of an earlier request never replaces a later one
      setLoading(true);
      try {
        const m = await loader(refresh);
        if (mine !== generation.current) return null;
        setModel(m);
        setError(null);
        return m;
      } catch (e) {
        if (mine === generation.current) setError(e instanceof Error ? e.message : String(e));
        return null;
      } finally {
        if (mine === generation.current) setLoading(false);
      }
    },
    [loader],
  );

  useEffect(() => {
    void reload(false);
  }, [reload]);

  const index = useMemo(() => (model ? new ModelIndex(model) : null), [model]);
  return { model, index, loading, error, reload };
}
