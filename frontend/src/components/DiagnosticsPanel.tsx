import { useMemo, useState } from 'react';
import type { PilotStatus } from '../hooks/usePilot';
import type { ModelIndex } from '../model/ModelIndex';
import type { IRDiagnostic, PilotIssue, SourceLocation } from '../model/types';

/** The three validation layers, reported separately (a successful parse is not semantic validity). */
export type Engine = 'antlr' | 'extraction' | 'pilot';

export const ENGINE_LABEL: Record<Engine, string> = {
  antlr: 'ANTLR parser',
  extraction: 'Viewer extraction',
  pilot: 'SysML v2 Pilot',
};

/** IR diagnostics: syntax errors come from the generated ANTLR parser, everything else from the viewer's own
 *  extraction and name resolution (discovery, library, references, unsupported constructs). */
export function engineOf(d: IRDiagnostic): Engine {
  return d.stage === 'parse' ? 'antlr' : 'extraction';
}

interface Row {
  engine: Engine;
  severity: IRDiagnostic['severity'];
  code: string;
  file?: string;
  line?: number;
  column?: number;
  message: string;
  elementId?: string;
  relationshipId?: string;
}

const PILOT_SEVERITY: Record<string, IRDiagnostic['severity']> = { ERROR: 'error', WARNING: 'warning' };

function pilotRows(pilot: PilotStatus | undefined): Row[] {
  const files = pilot?.state?.result?.files ?? [];
  return files.flatMap((f) =>
    (f.issues ?? []).map((i: PilotIssue) => ({
      engine: 'pilot' as const,
      severity: PILOT_SEVERITY[i.severity] ?? 'info',
      code: [i.category, i.constraint ?? (i.code ? i.code.split('.').pop() : null)].filter(Boolean).join(' · ') || 'PILOT',
      file: f.path,
      line: i.line ?? undefined,
      column: i.column ?? undefined,
      message: i.possiblyConsequential ? `${i.message} (possibly a consequence of an unresolved reference on this line)` : i.message,
    })),
  );
}

const STATUS_CLASS: Record<string, string> = {
  VALID: 'ok',
  INVALID: 'error',
  VALIDATION_NOT_COMPLETED: 'warning',
  TOOL_ERROR: 'error',
  NOT_RUN: 'info',
};

/** Short status of the official validation, as shown in the toolbar and the drawer. */
export function pilotLabel(pilot: PilotStatus | undefined): { text: string; cls: string } {
  const s = pilot?.state;
  if (pilot?.error && !s) return { text: 'unreachable', cls: 'error' };
  if (!s || (s.state === 'running' && !s.result)) return { text: 'running…', cls: 'info' };
  if (!s.result) return { text: 'not run', cls: 'info' };
  const text = s.result.status + (s.state === 'running' ? ' (re-running…)' : !s.current ? ' (outdated)' : '');
  return { text, cls: STATUS_CLASS[s.result.status] ?? 'info' };
}

interface Props {
  index: ModelIndex;
  pilot?: PilotStatus;
  onSelect(id: string): void;
  onShowSource(loc: SourceLocation): void;
  onClose(): void;
}

export function DiagnosticsPanel({ index, pilot, onSelect, onShowSource, onClose }: Props) {
  const [severity, setSeverity] = useState<Set<IRDiagnostic['severity']>>(new Set(['error', 'warning']));
  const [engines, setEngines] = useState<Set<Engine>>(new Set(['antlr', 'extraction', 'pilot']));
  const s = index.model.summary;
  const rows: Row[] = useMemo(
    () => [...index.model.diagnostics.map((d) => ({ ...d, engine: engineOf(d) })), ...pilotRows(pilot)],
    [index, pilot],
  );
  const list = useMemo(() => rows.filter((d) => severity.has(d.severity) && engines.has(d.engine)), [rows, severity, engines]);
  const counts = useMemo(() => {
    const c = { error: 0, warning: 0, info: 0 };
    for (const d of rows) if (engines.has(d.engine)) c[d.severity] += 1;
    return c;
  }, [rows, engines]);
  const perEngine = useMemo(() => {
    const c: Record<Engine, number> = { antlr: 0, extraction: 0, pilot: 0 };
    for (const d of rows) c[d.engine] += 1;
    return c;
  }, [rows]);
  const toggle = <T,>(set: (f: (cur: Set<T>) => Set<T>) => void, k: T) =>
    set((cur) => {
      const n = new Set(cur);
      if (n.has(k)) n.delete(k);
      else n.add(k);
      return n;
    });

  const result = pilot?.state?.result ?? null;
  const status = pilotLabel(pilot);

  return (
    <div className="drawer" aria-label="Diagnostics">
      <div className="drawer-head">
        <b>Diagnostics</b>
        <div className="summary">
          <span>files <b>{s.filesParsed}/{s.filesDiscovered}</b></span>
          <span>elements <b>{s.elements}</b></span>
          <span>relationships <b>{s.relationshipsResolved}</b> resolved / <b>{s.relationshipsUnresolved}</b> not</span>
          <span>parse errors <b>{s.parseErrors}</b></span>
          <span>semantic errors <b>{s.semanticErrors}</b></span>
          <span>unsupported <b>{s.unsupportedConstructs}</b></span>
        </div>
        <span className="spacer" />
        {(['antlr', 'extraction', 'pilot'] as const).map((k) => (
          <button key={k} className={`chip${engines.has(k) ? ' on' : ''}`} onClick={() => toggle(setEngines, k)} title={`Show diagnostics of: ${ENGINE_LABEL[k]}`}>
            {ENGINE_LABEL[k]} {perEngine[k]}
          </button>
        ))}
        {(['error', 'warning', 'info'] as const).map((k) => (
          <button key={k} className={`chip${severity.has(k) ? ' on' : ''}`} onClick={() => toggle(setSeverity, k)}>
            <span className={`sev ${k}`}>{k}</span>
            {counts[k]}
          </button>
        ))}
        <button className="btn small" onClick={onClose}>
          Close
        </button>
      </div>
      <div className="pilot-status" data-testid="pilot-status">
        <b>Official validation</b>
        <span>{result?.pilot ? `SysML v2 Pilot Implementation ${result.pilot.version} (${result.pilot.tag})` : 'SysML v2 Pilot Implementation'}</span>
        <span className={`sev ${status.cls}`} data-testid="pilot-status-label">{status.text}</span>
        {result && <span className="pilot-reason">{result.reason}</span>}
        {pilot?.error && <span className="sev error">validation service: {pilot.error}</span>}
        <span className="spacer" />
        {pilot && (
          <button className="btn small" onClick={pilot.rerun} disabled={pilot.state?.state === 'running'} title="Run the official validation again">
            Re-run
          </button>
        )}
      </div>
      {result && result.status === 'TOOL_ERROR' && result.stderrTail && result.stderrTail.length > 0 && (
        <pre className="pilot-stderr">{result.stderrTail.join('\n')}</pre>
      )}
      <div className="drawer-body">
        {list.length === 0 ? (
          <div className="empty">No diagnostics at the selected severities and engines.</div>
        ) : (
          <table className="diag-table">
            <tbody>
              {list.map((d, i) => (
                <tr
                  key={i}
                  onClick={() => {
                    if (d.relationshipId) onSelect(`rel:${d.relationshipId}`);
                    else if (d.elementId) onSelect(d.elementId);
                    else if (d.file && d.line) onShowSource({ file: d.file, line: d.line, column: d.column ?? 1, endLine: d.line, endColumn: d.column ?? 1 });
                  }}
                >
                  <td style={{ width: 70 }}><span className={`sev ${d.severity}`}>{d.severity}</span></td>
                  <td className="engine">{ENGINE_LABEL[d.engine]}</td>
                  <td className="code">{d.code}</td>
                  <td className="where">{d.file ? `${d.file}${d.line ? `:${d.line}:${d.column ?? 1}` : ''}` : '—'}</td>
                  <td>{d.message}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {result?.scope && <div className="pilot-scope">{result.scope}</div>}
    </div>
  );
}
