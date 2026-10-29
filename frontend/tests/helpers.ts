import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { ModelIndex } from '../src/model/ModelIndex';
import type { IRModel } from '../src/model/types';

const here = dirname(fileURLToPath(import.meta.url));

/** IR generated from the bundled example model (examples/weather-station) by `npm run fixtures` (backend extractor). */
export function exampleModel(): IRModel {
  return JSON.parse(readFileSync(join(here, 'fixtures', 'example-ir.json'), 'utf-8')) as IRModel;
}

/** IR generated from backend/tests/fixtures/multi (flows, behaviour, satisfy/verify, errors). */
export function multiModel(): IRModel {
  return JSON.parse(readFileSync(join(here, 'fixtures', 'multi-ir.json'), 'utf-8')) as IRModel;
}

/** IR generated from backend/tests/fixtures/crosshier: hierarchy-crossing edges and non-package imports (S1). */
export function crossHierarchyModel(): IRModel {
  return JSON.parse(readFileSync(join(here, 'fixtures', 'crosshier-ir.json'), 'utf-8')) as IRModel;
}

/** IR of the multi fixture extracted with the parser of the 2024-04.1 grammar (other metamodel element names). */
export function releaseModel(release: string, name: 'multi-ir.json'): IRModel {
  return JSON.parse(readFileSync(join(here, 'fixtures', 'releases', release, name), 'utf-8')) as IRModel;
}

/** Standard-library release and commit the current fixture was extracted with (follows the pinned toolchain). */
export function fixtureLibrary(): { release: string; commit: string } {
  const lib = exampleModel().libraries![0];
  return { release: lib.release as string, commit: lib.commit as string };
}

export const example = () => new ModelIndex(exampleModel());
export const multi = () => new ModelIndex(multiModel());
export const crossHierarchy = () => new ModelIndex(crossHierarchyModel());
