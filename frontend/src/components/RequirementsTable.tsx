import { useMemo } from 'react';
import { CLAIM_NOTE, PLANNED_NOTE, requirementRows } from '../diagrams/requirements';
import type { ModelIndex } from '../model/ModelIndex';

interface Props {
  index: ModelIndex;
  selectedId: string | null;
  onSelect(id: string): void;
}

export function RequirementsTable({ index, selectedId, onSelect }: Props) {
  const rows = useMemo(() => requirementRows(index), [index]);
  const name = (id: string) => index.get(id)?.name ?? id;
  return (
    <div className="req-table-wrap">
      <p className="req-table-note" data-testid="req-table-note">
        {CLAIM_NOTE} {PLANNED_NOTE}
      </p>
      <table className="req-table" data-testid="req-table">
        <thead>
          <tr>
            <th>ID</th>
            <th>Element</th>
            <th>Kind</th>
            <th>Text</th>
            <th>Defined by / usages</th>
            <th>Satisfaction claim (satisfy)</th>
            <th>Planned verification (verify)</th>
            <th>Catalog verification</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id} className={selectedId === r.id ? 'sel' : ''} onClick={() => onSelect(r.id)}>
              <td className="mono">
                {r.reqId ?? '—'}
                {r.reqIdSource === 'catalog' && <div style={{ fontSize: 10, color: 'var(--text-3)' }}>catalog</div>}
              </td>
              <td className="mono">{r.name}</td>
              <td>{r.kind.replace('Requirement', 'requirement ').replace('Definition', 'def').replace('Usage', '').trim()}</td>
              <td style={{ maxWidth: 420 }}>
                {r.text ?? <span style={{ color: 'var(--text-3)' }}>—</span>}
                {r.textSource === 'catalog' && <span style={{ color: 'var(--text-3)' }}> (catalog)</span>}
              </td>
              <td className="mono">{[...r.definedBy.map(name), ...r.usages.map(name)].join(', ') || '—'}</td>
              <td className="mono">{r.satisfiedBy.map(name).join(', ') || <span style={{ color: 'var(--text-3)' }}>none</span>}</td>
              <td className="mono">{r.verifiedBy.map(name).join(', ') || <span style={{ color: 'var(--text-3)' }}>none</span>}</td>
              <td>{r.catalog?.verification_method ? String(r.catalog.verification_method) : '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
