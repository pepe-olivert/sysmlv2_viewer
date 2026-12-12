// TypeScript view of the intermediate representation (backend/schema/ir.schema.json, schemaVersion 1.2.0).

export type ResolutionStatus = 'resolved' | 'library' | 'partial' | 'missing-import' | 'unresolved' | 'ambiguous';

export interface SourceLocation {
  file: string;
  line: number;
  column: number;
  endLine: number;
  endColumn: number;
}

export interface FeatureValue {
  operator: string;
  expression: string;
  isDefault?: boolean;
  isInitial?: boolean;
  literal?: { type: string; value: unknown };
}

export interface IRElement {
  id: string;
  name: string | null;
  shortName?: string;
  qualifiedName: string | null;
  kind: string;
  category: 'package' | 'definition' | 'usage' | 'relationship';
  keyword?: string;
  owner: string | null;
  ownedElements: string[];
  owningPackage: string | null;
  location: SourceLocation;
  modifiers?: Record<string, string | boolean>;
  multiplicity?: { text: string; lower?: string; upper?: string };
  value?: FeatureValue;
  documentation?: string[];
  comments?: string[];
  details?: Record<string, unknown>;
  inErrorRegion?: boolean;
  /** 'library' for elements of the SysML v2 standard library (IR 1.1); model elements omit it */
  origin?: 'model' | 'library';
  relationships: string[];
  resolution: ResolutionStatus | 'n/a';
  derived?: {
    typedBy?: string[];
    effectiveTypes?: string[];
    generals?: string[];
    effectiveFeatures?: { id: string; inheritedFrom?: string }[];
  };
}

export interface IRRef {
  text: string;
  segments: string[];
  conjugated?: boolean;
  global?: boolean; // SysML 2026-08 '$::' qualification
}

export interface IRRelationship {
  id: string;
  type: string;
  source: string | null;
  target: string | null;
  owner: string | null;
  status: ResolutionStatus;
  sourceStatus?: ResolutionStatus;
  targetStatus?: ResolutionStatus;
  sourceRef?: IRRef;
  targetRef?: IRRef;
  sourcePath?: string[];
  targetPath?: string[];
  candidates?: string[];
  message?: string;
  location: SourceLocation;
  attributes?: Record<string, unknown>;
}

/** details.view of a view usage (backend/sysml_ir/views.py): what the view exposes, filters and renders. */
export interface ViewDetails {
  /** qualified name of the rendering (e.g. Views::asInterconnectionDiagram), as written if unresolved, null if none */
  rendering: string | null;
  /** ids of the view's Expose relationships */
  exposes: string[];
  filters: { text: string; declaredIn: string; supported: boolean; reason?: string }[];
  /** exposed elements that pass every supported filter, in model order */
  members: string[];
}

export function viewDetails(el: IRElement | undefined): ViewDetails | undefined {
  const v = el?.details?.view as ViewDetails | undefined;
  return v && Array.isArray(v.members) ? v : undefined;
}

export interface IRDiagnostic {
  severity: 'error' | 'warning' | 'info';
  code: string;
  stage: string;
  message: string;
  file?: string;
  line?: number;
  column?: number;
  elementId?: string;
  relationshipId?: string;
}

export interface CatalogEntry {
  externalId: string;
  elementName: string | null;
  elementId?: string;
  status: 'linked' | 'unmatched' | 'ambiguous';
  fields: Record<string, unknown>;
  candidates?: string[];
}

/** Library element as emitted in IR 1.1 'libraryElements' (referenced elements only). */
export interface IRLibraryElement {
  id: string;
  name: string | null;
  shortName?: string;
  qualifiedName: string | null;
  kind: string;
  category: IRElement['category'];
  keyword?: string | null;
  owner: string | null;
  origin: 'library';
  location: SourceLocation;
  generals?: string[];
  documentation?: string[];
  modifiers?: Record<string, string | boolean>;
}

export interface IRLibraryInfo {
  name?: string;
  release?: string;
  repository?: string | null;
  commit?: string | null;
  status: 'loaded' | 'loaded-unverified' | 'loaded-modified' | 'missing' | 'disabled';
  files?: number;
  verifiedFiles?: number;
  parseErrors?: number;
  elements?: number;
}

export interface IRModel {
  schemaVersion: string;
  generator: { name: string; version: string; parser: Record<string, unknown> };
  model: { name: string; rootDirectory: string };
  files: { path: string; status: string; sha256?: string; lines?: number; syntaxErrors?: number; rootElements?: string[] }[];
  elements: IRElement[];
  relationships: IRRelationship[];
  diagnostics: IRDiagnostic[];
  summary: {
    filesDiscovered: number;
    filesParsed: number;
    elements: number;
    relationships: number;
    relationshipsResolved: number;
    relationshipsUnresolved: number;
    parseErrors: number;
    semanticErrors: number;
    semanticWarnings?: number;
    unsupportedConstructs: number;
    systemRoots: string[];
    [key: string]: unknown;
  };
  libraries?: IRLibraryInfo[];
  libraryElements?: IRLibraryElement[];
  requirementCatalog?: {
    label: string;
    path: string;
    note?: string;
    entries: CatalogEntry[];
  };
}

/** One issue reported by the official SysML v2 Pilot Implementation (validation/sysmlval/pilot.py). */
export interface PilotIssue {
  severity: 'ERROR' | 'WARNING' | 'INFO' | string;
  code: string | null;
  message: string;
  line?: number | null;
  column?: number | null;
  /** SYNTAX | NAME_RESOLUTION | SEMANTIC */
  category?: string;
  constraint?: string | null;
  possiblyConsequential?: boolean;
}

/** Result of one Pilot run over all model files. VALID only means: no errors from the Pilot's implemented checks. */
export interface PilotResult {
  tool: 'pilot';
  status: 'VALID' | 'INVALID' | 'VALIDATION_NOT_COMPLETED' | 'TOOL_ERROR' | 'NOT_RUN';
  reason: string;
  scope?: string;
  pilot?: { name: string; version: string; tag: string; commit: string };
  standardLibrary?: string;
  durationSeconds?: number;
  files?: { path: string; loaded?: boolean; validated?: boolean; issues?: PilotIssue[] }[];
  counts?: { errors: number; warnings: number; infos: number };
  stderrTail?: string[];
}

/** GET /api/validation/pilot */
export interface PilotState {
  engine: 'pilot';
  state: 'idle' | 'running' | 'done';
  /** the result belongs to the model files as they are now */
  current: boolean;
  stale: boolean;
  startedAt: string | null;
  finishedAt: string | null;
  result: PilotResult | null;
}
