import { useCallback, useEffect, useMemo, useState } from 'react';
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
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(
    async (refresh = false) => {
      setLoading(true);
      try {
        const m = await loader(refresh);
        setModel(m);
        setError(null);
        return m;
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
        return null;
      } finally {
        setLoading(false);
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
