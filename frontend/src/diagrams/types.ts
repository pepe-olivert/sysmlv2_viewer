import type { KindGroup } from '../model/ModelIndex';

export type Direction = 'RIGHT' | 'DOWN';

export type EdgeKind =
  | 'composition'
  | 'typing'
  | 'specialization'
  | 'redefinition'
  | 'connection'
  | 'interface'
  | 'flow'
  | 'binding'
  | 'allocation'
  | 'succession'
  | 'transition'
  | 'initial'
  | 'import'
  | 'reference'
  | 'library'
  | 'satisfy'
  | 'verify'
  | 'dependency'
  | 'perform';

export interface DPort {
  id: string;
  elementId: string;
  label: string;
  side: 'WEST' | 'EAST' | 'NORTH' | 'SOUTH';
  direction?: 'in' | 'out' | 'inout';
  typeLabel?: string;
  inherited?: boolean;
}

export interface DRow {
  text: string;
  elementId?: string;
  inherited?: boolean;
}

export interface DCompartment {
  title: string;
  rows: DRow[];
}

export type NodeVariant =
  | 'definition'
  | 'usage'
  | 'package'
  | 'requirement'
  | 'group'
  | 'context'
  | 'pseudo'
  | 'library'
  | 'hub';

export interface DNode {
  id: string;
  elementId?: string;
  parent?: string;
  variant: NodeVariant;
  group: KindGroup | 'library';
  stereotype?: string;
  title: string;
  subtitle?: string;
  badges?: { text: string; tone?: 'id' | 'catalog' | 'warn' | 'muted' }[];
  text?: string;
  textSource?: string;
  compartments?: DCompartment[];
  ports?: DPort[];
  expandable?: boolean;
  expanded?: boolean;
  isGroup?: boolean;
  inherited?: boolean;
  status?: string;
}

export interface DEdge {
  id: string;
  source: string;
  target: string;
  sourcePort?: string;
  targetPort?: string;
  kind: EdgeKind;
  label?: string;
  relationshipIds: string[];
  status?: string;
}

export interface DiagramGraph {
  nodes: DNode[];
  edges: DEdge[];
  notices: string[];
  direction: Direction;
}

export const EDGE_LEGEND: Record<EdgeKind, string> = {
  composition: 'Composition (owned part feature)',
  typing: 'Defined by (feature typing)',
  specialization: 'Specialization / subclassification',
  redefinition: 'Redefinition',
  connection: 'Connection (connect)',
  interface: 'Interface usage',
  flow: 'Flow (item flow)',
  binding: 'Binding (bind)',
  allocation: 'Allocation',
  succession: 'Succession (then / first)',
  transition: 'Transition',
  initial: 'Entry / initial succession',
  import: 'Import',
  reference: 'Resolved cross-package references',
  library: 'Unresolved standard-library references',
  satisfy: 'Satisfy',
  verify: 'Verify',
  dependency: 'Dependency',
  perform: 'Perform / exhibit reference',
};
