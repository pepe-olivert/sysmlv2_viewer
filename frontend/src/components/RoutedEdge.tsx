import { memo } from 'react';
import { BaseEdge, EdgeLabelRenderer, getSmoothStepPath, type Edge, type EdgeProps } from '@xyflow/react';
import type { EdgeKind } from '../diagrams/types';
import type { Point, RoutedEdgeData } from '../layouts/elk';

type RoutedEdgeType = Edge<RoutedEdgeData & { free?: boolean; hl?: 'hl' | 'dim' }>;

/** Marker drawn at the source ('start') or target ('end') of an edge, per relationship kind. */
const MARKERS: Partial<Record<EdgeKind, { start?: string; end?: string; dash?: string; width?: number }>> = {
  composition: { start: 'diamond' },
  typing: { end: 'open', dash: '5 4' },
  specialization: { end: 'triangle' },
  redefinition: { end: 'triangle', dash: '5 4' },
  connection: { width: 1.8 },
  interface: { width: 3.2 },
  flow: { end: 'filled', width: 1.8 },
  binding: { dash: '2 3', width: 1.6 },
  allocation: { end: 'open', dash: '6 3' },
  succession: { end: 'filled' },
  transition: { end: 'filled', width: 1.6 },
  initial: { end: 'filled' },
  import: { end: 'open', dash: '6 4' },
  reference: { end: 'open', dash: '2 4' },
  library: { end: 'open', dash: '2 4' },
  satisfy: { end: 'open', dash: '6 4' },
  verify: { end: 'open', dash: '6 4' },
  dependency: { end: 'open', dash: '6 4' },
  perform: { end: 'open', dash: '4 3' },
};

export function markerShape(shape: string) {
  switch (shape) {
    case 'diamond':
      return <path d="M0,5 L6,1 L12,5 L6,9 Z" fill="currentColor" />;
    case 'triangle':
      return <path d="M1,1 L11,5 L1,9 Z" fill="var(--canvas)" stroke="currentColor" strokeWidth="1.3" />;
    case 'filled':
      return <path d="M0,1 L10,5 L0,9 Z" fill="currentColor" />;
    default:
      return <path d="M1,1 L10,5 L1,9" fill="none" stroke="currentColor" strokeWidth="1.4" />;
  }
}

function roundedPath(points: Point[], r = 5): string {
  if (points.length < 2) return '';
  let d = `M ${points[0].x} ${points[0].y}`;
  for (let i = 1; i < points.length - 1; i++) {
    const p0 = points[i - 1];
    const p1 = points[i];
    const p2 = points[i + 1];
    const d1 = Math.hypot(p1.x - p0.x, p1.y - p0.y);
    const d2 = Math.hypot(p2.x - p1.x, p2.y - p1.y);
    const rr = Math.min(r, d1 / 2, d2 / 2);
    const a = { x: p1.x - ((p1.x - p0.x) / (d1 || 1)) * rr, y: p1.y - ((p1.y - p0.y) / (d1 || 1)) * rr };
    const b = { x: p1.x + ((p2.x - p1.x) / (d2 || 1)) * rr, y: p1.y + ((p2.y - p1.y) / (d2 || 1)) * rr };
    d += ` L ${a.x} ${a.y} Q ${p1.x} ${p1.y} ${b.x} ${b.y}`;
  }
  const last = points[points.length - 1];
  return `${d} L ${last.x} ${last.y}`;
}

function RoutedEdgeImpl(props: EdgeProps<RoutedEdgeType>) {
  const { id, data, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition } = props;
  const kind = data?.d.kind ?? 'connection';
  const m = MARKERS[kind] ?? {};
  let path: string;
  let labelX: number | undefined;
  let labelY: number | undefined;
  if (data && !data.free && data.points.length >= 2) {
    path = roundedPath(data.points);
    if (data.labelPos && data.labelSize) {
      labelX = data.labelPos.x + data.labelSize.width / 2;
      labelY = data.labelPos.y + data.labelSize.height / 2;
    } else {
      const mid = data.points[Math.floor(data.points.length / 2)];
      labelX = mid.x;
      labelY = mid.y;
    }
  } else {
    [path, labelX, labelY] = getSmoothStepPath({ sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, borderRadius: 6 });
  }
  const safeId = id.replace(/[^a-zA-Z0-9_-]/g, '_');
  const label = data?.d.label;
  return (
    <g className={`e-${kind}${data?.hl === 'hl' ? ' edge-hl' : data?.hl === 'dim' ? ' edge-dim' : ''}`} data-testid={`edge-${id}`}>
      <defs>
        {m.start && (
          <marker id={`ms-${safeId}`} markerWidth="12" markerHeight="10" refX="0" refY="5" orient="auto-start-reverse" markerUnits="userSpaceOnUse" style={{ color: 'var(--ec)' }}>
            {markerShape(m.start)}
          </marker>
        )}
        {m.end && (
          <marker id={`me-${safeId}`} markerWidth="12" markerHeight="10" refX="10" refY="5" orient="auto" markerUnits="userSpaceOnUse" style={{ color: 'var(--ec)' }}>
            {markerShape(m.end)}
          </marker>
        )}
      </defs>
      <BaseEdge
        id={id}
        path={path}
        className="sx-edge"
        markerStart={m.start ? `url(#ms-${safeId})` : undefined}
        markerEnd={m.end ? `url(#me-${safeId})` : undefined}
        style={{ strokeDasharray: m.dash, strokeWidth: m.width }}
        interactionWidth={12}
      />
      {label && labelX !== undefined && labelY !== undefined && (
        <EdgeLabelRenderer>
          <div
            className={`sx-edge-label nodrag nopan${data?.hl === 'dim' ? ' dim' : ''}`}
            style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)` }}
            title={label}
          >
            {label}
          </div>
        </EdgeLabelRenderer>
      )}
    </g>
  );
}

export const RoutedEdge = memo(RoutedEdgeImpl);
export const edgeTypes = { routed: RoutedEdge };
export { MARKERS };
