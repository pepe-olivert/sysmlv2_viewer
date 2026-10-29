import { memo, useContext } from 'react';
import { Handle, Position, type Node, type NodeProps } from '@xyflow/react';
import type { ElementNodeData, PortLayout } from '../../layouts/elk';
import { DiagramActionsContext } from './DiagramContext';

type ElementNodeType = Node<ElementNodeData & { hl?: string }>;

const SIDE: Record<PortLayout['side'], Position> = {
  WEST: Position.Left,
  EAST: Position.Right,
  NORTH: Position.Top,
  SOUTH: Position.Bottom,
};

export function PortHandles({ ports, width }: { ports: PortLayout[]; width: number }) {
  return (
    <>
      {ports.map((p) => {
        // arrow glyph points along the flow direction (into the part for 'in', out of it for 'out')
        const pointsLeft = (p.side === 'WEST' && p.direction === 'out') || (p.side !== 'WEST' && p.direction === 'in');
        const labelStyle: React.CSSProperties =
          p.side === 'WEST'
            ? { left: p.x + 14, top: p.y - 1 }
            : { right: width - p.x + 4, top: p.y - 1, textAlign: 'right' };
        return (
          <div key={p.id}>
            <Handle
              id={p.id}
              type="source"
              position={SIDE[p.side]}
              className={`sx-port dir-${p.direction ?? 'none'}${pointsLeft ? ' flip' : ''}`}
              style={{ left: p.x, top: p.y }}
              isConnectable={false}
              title={`${p.direction ? `${p.direction} ` : ''}port ${p.label}${p.typeLabel ? ` : ${p.typeLabel}` : ''}`}
            />
            <span className="sx-port-label" style={labelStyle}>
              {p.inherited ? '^' : ''}
              {p.label}
            </span>
          </div>
        );
      })}
    </>
  );
}

export const HiddenHandles = ({ direction }: { direction: 'RIGHT' | 'DOWN' }) => (
  <>
    <Handle id="in" type="target" position={direction === 'RIGHT' ? Position.Left : Position.Top} className="hidden-handle" isConnectable={false} />
    <Handle id="out" type="source" position={direction === 'RIGHT' ? Position.Right : Position.Bottom} className="hidden-handle" isConnectable={false} />
  </>
);

function ElementNodeImpl({ id, data }: NodeProps<ElementNodeType>) {
  const { d, ports, width, height, hl } = data;
  const actions = useContext(DiagramActionsContext);
  const cls = ['sx-node', `v-${d.variant}`, `g-${d.group}`, d.inherited ? 'inherited' : '', hl ? `hl-${hl}` : '']
    .filter(Boolean)
    .join(' ');
  if (d.variant === 'hub') {
    return (
      <div className={`sx-hub g-${d.group}`} style={{ width, height }}>
        <HiddenHandles direction={actions.direction} />
        {d.title}
      </div>
    );
  }
  return (
    <div className={cls} style={{ width, height }} data-element-id={d.elementId} data-testid={`node-${d.elementId ?? id}`}>
      <HiddenHandles direction={actions.direction} />
      <div className="sx-head">
        {d.stereotype && <div className="sx-stereo">{d.stereotype}</div>}
        <div className="sx-title" title={d.title}>
          {d.title}
        </div>
        {d.subtitle && (
          <div className="sx-sub" title={d.subtitle}>
            {d.subtitle}
          </div>
        )}
        {!!d.badges?.length && (
          <div className="sx-badges">
            {d.badges.map((b, i) => (
              <span key={i} className={`badge ${b.tone ?? ''}`} title={b.tone === 'catalog' ? 'Identifier from the external requirement catalog' : undefined}>
                {b.text}
              </span>
            ))}
          </div>
        )}
      </div>
      {d.text && (
        <div className="sx-text">
          {d.text}
          {d.textSource === 'catalog' && <span className="src"> (catalog)</span>}
        </div>
      )}
      {d.compartments?.map((c) => (
        <div className="sx-comp" key={c.title}>
          <div className="sx-comp-title">{c.title}</div>
          {c.rows.map((r, i) => (
            <div key={i} className={`sx-row${r.inherited ? ' inh' : ''}`} title={r.text}>
              {r.text}
            </div>
          ))}
        </div>
      ))}
      <PortHandles ports={ports} width={width} />
      {d.expandable && (
        <button
          className="sx-toggle nodrag"
          title={d.expanded ? 'Collapse' : 'Expand'}
          onClick={(e) => {
            e.stopPropagation();
            actions.onToggle(id, !!d.expanded);
          }}
        >
          {d.expanded ? '−' : '+'}
        </button>
      )}
    </div>
  );
}

export const ElementNode = memo(ElementNodeImpl);

function GroupNodeImpl({ data }: NodeProps<ElementNodeType>) {
  const { d, ports, width, height, hl } = data;
  const actions = useContext(DiagramActionsContext);
  return (
    <div className={`sx-group v-${d.variant} g-${d.group}${hl ? ` hl-${hl}` : ''}`} style={{ width, height }} data-testid={`group-${d.elementId ?? d.id}`}>
      <HiddenHandles direction={actions.direction} />
      <div className="sx-group-head">
        {d.stereotype && <div className="sx-stereo">{d.stereotype}</div>}
        <div className="sx-title">
          {d.title}
          {d.subtitle && <span className="sx-sub"> {d.subtitle}</span>}
        </div>
      </div>
      <PortHandles ports={ports} width={width} />
    </div>
  );
}

export const GroupNode = memo(GroupNodeImpl);

function PseudoNodeImpl({ data }: NodeProps<ElementNodeType>) {
  const actions = useContext(DiagramActionsContext);
  const { d } = data;
  return (
    <div className={`sx-pseudo${d.title ? ' labeled' : ''}`} title={d.title ? `${d.title} (not resolved in this model)` : 'initial'}>
      <HiddenHandles direction={actions.direction} />
      {d.title}
    </div>
  );
}

export const PseudoNode = memo(PseudoNodeImpl);

export const nodeTypes = { element: ElementNode, container: GroupNode, pseudo: PseudoNode };
