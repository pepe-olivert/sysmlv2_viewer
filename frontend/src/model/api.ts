import type { IRModel, PilotState } from './types';

export type { PilotState };

export const SUPPORTED_SCHEMA_MAJOR = 1;

export async function fetchModel(refresh = false): Promise<IRModel> {
  const res = await fetch(`/api/model${refresh ? '?refresh=1' : ''}`, { cache: 'no-store' });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).error ?? detail;
    } catch {
      /* not JSON */
    }
    throw new Error(`Model service error (${res.status}): ${detail}`);
  }
  const model = (await res.json()) as IRModel;
  const major = Number(String(model.schemaVersion).split('.')[0]);
  if (major !== SUPPORTED_SCHEMA_MAJOR) {
    throw new Error(`Unsupported IR schema version ${model.schemaVersion} (viewer supports ${SUPPORTED_SCHEMA_MAJOR}.x)`);
  }
  return model;
}

export async function fetchSource(file: string): Promise<string> {
  const res = await fetch(`/api/source?file=${encodeURIComponent(file)}`, { cache: 'no-store' });
  if (!res.ok) throw new Error(`Cannot load ${file} (${res.status})`);
  return (await res.json()).text as string;
}

/** Official Pilot validation state; ``refresh`` starts a new run even if the model did not change. */
export async function fetchPilot(refresh = false): Promise<PilotState> {
  const res = await fetch(`/api/validation/pilot${refresh ? '?refresh=1' : ''}`, { cache: 'no-store' });
  if (!res.ok) throw new Error(`Validation service error (${res.status})`);
  return (await res.json()) as PilotState;
}
