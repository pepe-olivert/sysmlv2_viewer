import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { ReactFlowProvider } from '@xyflow/react';
import { describe, expect, it, vi } from 'vitest';
import App from '../src/App';
import { DiagnosticsPanel, engineOf, pilotLabel } from '../src/components/DiagnosticsPanel';
import { Inspector } from '../src/components/Inspector';
import { ModelExplorer } from '../src/components/ModelExplorer';
import type { PilotStatus } from '../src/hooks/usePilot';
import { ModelIndex } from '../src/model/ModelIndex';
import type { IRModel, PilotResult, PilotState } from '../src/model/types';
import { example, exampleModel, fixtureLibrary, multi, multiModel } from './helpers';

describe('Inspector', () => {
  it('shows source data for the selected element', () => {
    const index = example();
    const onShowSource = vi.fn();
    const id = 'StationStructure::WeatherStation::controller';
    render(<Inspector index={index} selectedId={id} onSelect={() => {}} onShowSource={onShowSource} onCopy={() => {}} />);
    const panel = screen.getByTestId('inspector');
    expect(within(panel).getByText('controller', { selector: 'h2' })).toBeTruthy();
    expect(within(panel).getByText('PartUsage')).toBeTruthy();
    // qualified name and stable id
    expect(within(panel).getAllByText(id, { selector: 'dd' })).toHaveLength(2);
    const loc = index.get(id)!.location;
    expect(within(panel).getByText(`03_Structure.sysml:${loc.line}:${loc.column}`)).toBeTruthy();
    fireEvent.click(within(panel).getByText('View source'));
    expect(onShowSource).toHaveBeenCalledWith(loc);
    expect(within(panel).getAllByText('Controller').length).toBeGreaterThan(0); // defined by Controller
  });

  it('identifies redefined features', () => {
    render(<Inspector index={example()} selectedId="StationSystem::station::power::capacity_Wh" onSelect={() => {}} onShowSource={() => {}} onCopy={() => {}} />);
    const panel = screen.getByTestId('inspector');
    expect(within(panel).getByText('Redefines')).toBeTruthy();
    expect(within(panel).getByText('StationStructure::PowerSupply::capacity_Wh')).toBeTruthy();
    expect(within(panel).getByText(/implicit — taken from the redefined feature/)).toBeTruthy();
    expect(within(panel).getByText(/= 40\.0 \(Real\)/)).toBeTruthy();
  });

  it('shows relationship details: source text and resolved library identity', () => {
    const index = example();
    const rel = index.model.relationships.find((r) => r.type === 'FeatureTyping' && r.source === 'StationStructure::PowerSupply::capacity_Wh')!;
    render(<Inspector index={index} selectedId={`rel:${rel.id}`} onSelect={() => {}} onShowSource={() => {}} onCopy={() => {}} />);
    const panel = screen.getByTestId('inspector');
    expect(within(panel).getByText('resolved')).toBeTruthy();
    expect(within(panel).getByText('as written: Real')).toBeTruthy();
    expect(within(panel).getByTitle('ScalarValues::Real')).toBeTruthy();
  });

  it('shows library elements as external, with origin, release and source', () => {
    const onShowSource = vi.fn();
    render(<Inspector index={example()} selectedId="ScalarValues::Real" onSelect={() => {}} onShowSource={onShowSource} onCopy={() => {}} />);
    const panel = screen.getByTestId('inspector');
    const lib = fixtureLibrary();
    expect(within(panel).getByTestId('library-origin').textContent).toContain(`SysML v2 standard library release ${lib.release} (${lib.commit.slice(0, 10)})`);
    expect(within(panel).getByTestId('library-origin').textContent).toContain('Not part of the model.');
    expect(within(panel).getByText('DataType')).toBeTruthy();
    expect(within(panel).getByText('Complex')).toBeTruthy(); // specializes ScalarValues::Complex
    // 8 attribute typings by Real and 2 'import ScalarValues::Real' in 01_Types and 03_Structure
    expect(within(panel).getByText(/Referenced by the model \(10\)/)).toBeTruthy();
    fireEvent.click(within(panel).getByText('View source'));
    expect(onShowSource.mock.calls[0][0].file).toBe('sysml.library/Kernel Libraries/Kernel Data Type Library/ScalarValues.kerml');
  });
});

describe('Inspector traceability', () => {
  it('lists satisfaction claims of a requirement, and no evidence', () => {
    const onSelect = vi.fn();
    render(<Inspector index={example()} selectedId="StationSystem::massLimit" onSelect={onSelect} onShowSource={() => {}} onCopy={() => {}} />);
    const traces = screen.getByTestId('requirement-traces');
    expect(within(traces).getByText('station')).toBeTruthy();
    expect(within(traces).getByText('not part of the SysML model')).toBeTruthy();
    fireEvent.click(within(traces).getByText('station'));
    expect(onSelect).toHaveBeenCalledWith('StationSystem::station');
  });

  it('marks verification cases as planned and satisfy relationships as claims', () => {
    const index = multi();
    const { unmount } = render(<Inspector index={index} selectedId="Reqs::MassTest" onSelect={() => {}} onShowSource={() => {}} onCopy={() => {}} />);
    expect(screen.getByTestId('trace-semantics').textContent).toMatch(/^Planned verification: .*not executed/);
    unmount();
    const sat = example().model.relationships.find((r) => r.type === 'Satisfy')!;
    render(<Inspector index={example()} selectedId={`rel:${sat.id}`} onSelect={() => {}} onShowSource={() => {}} onCopy={() => {}} />);
    expect(screen.getByTestId('trace-semantics').textContent).toMatch(/^Satisfaction claim: .*not verification evidence/);
    expect(screen.getByText('06_System.sysml:' + sat.location.line + ':' + sat.location.column)).toBeTruthy();
  });
});

describe('ModelExplorer', () => {
  it('filters by name and by element kind', () => {
    const index = example();
    const onSelect = vi.fn();
    render(<ModelExplorer index={index} selectedId={null} onSelect={onSelect} onOpen={() => {}} onOpenFile={() => {}} />);
    fireEvent.change(screen.getByLabelText('Filter elements by name'), { target: { value: 'controller' } });
    expect(screen.getByTestId('tree-StationStructure::WeatherStation::controller')).toBeTruthy();
    expect(screen.queryByTestId('tree-StationStructure::PowerSupply')).toBeNull();
    fireEvent.click(screen.getByTestId('tree-StationStructure::WeatherStation::controller'));
    expect(onSelect).toHaveBeenCalledWith('StationStructure::WeatherStation::controller');

    fireEvent.change(screen.getByLabelText('Filter elements by name'), { target: { value: '' } });
    fireEvent.click(screen.getByText(/^Requirements/));
    expect(screen.getByTestId('tree-StationRequirements::MassLimit')).toBeTruthy();
    expect(screen.queryByTestId('tree-StationStructure::PowerSupply')).toBeNull();
  });
});

// -- diagnostics: ANTLR parser, viewer extraction and the official Pilot validation, reported separately ----------------

function pilotState(result: PilotResult | null, extra: Partial<PilotState> = {}): PilotState {
  return { engine: 'pilot', state: 'done', current: true, stale: false, startedAt: null, finishedAt: null, result, ...extra };
}

const status = (state: PilotState | null, error: string | null = null): PilotStatus => ({ state, error, rerun: vi.fn() });

const PILOT = { name: 'SysML v2 Pilot Implementation', version: '0.62.0', tag: '2026-08', commit: 'x' };

function brokenModel(): IRModel {
  // the multi fixture plus one ANTLR syntax error
  const m = multiModel();
  return {
    ...m,
    summary: { ...m.summary, parseErrors: 1 },
    diagnostics: [
      { severity: 'error', code: 'PARSE_ERROR', stage: 'parse', message: "mismatched input ';'", file: 'bad.sysml', line: 3, column: 18 },
      ...m.diagnostics,
    ],
  };
}

describe('DiagnosticsPanel', () => {
  it('attributes each diagnostic to the engine that produced it', () => {
    const index = new ModelIndex(brokenModel());
    expect(engineOf(index.model.diagnostics[0])).toBe('antlr');
    expect(index.model.diagnostics.slice(1).every((d) => engineOf(d) === 'extraction')).toBe(true);
    const result: PilotResult = {
      tool: 'pilot', status: 'INVALID', reason: '1 error(s) reported by official validation', pilot: PILOT,
      files: [{ path: 'b_system.sysml', issues: [{ severity: 'ERROR', code: 'org.eclipse.xtext.diagnostics.Diagnostic.Linking', category: 'NAME_RESOLUTION', constraint: null, message: "Couldn't resolve reference to Type 'DoesNotExist'.", line: 17, column: 20 }] }],
      counts: { errors: 1, warnings: 0, infos: 0 },
    };
    const onShowSource = vi.fn();
    render(<DiagnosticsPanel index={index} pilot={status(pilotState(result))} onSelect={() => {}} onShowSource={onShowSource} onClose={() => {}} />);
    const rows = screen.getByLabelText('Diagnostics').querySelectorAll('tbody tr');
    const parse = Array.from(rows).find((r) => r.textContent!.includes('PARSE_ERROR'))!;
    expect(parse.textContent).toContain('ANTLR parser');
    const pilotRow = Array.from(rows).find((r) => r.textContent!.includes("Couldn't resolve reference"))!;
    expect(pilotRow.textContent).toContain('SysML v2 Pilot');
    expect(pilotRow.textContent).toContain('b_system.sysml:17:20');
    expect(pilotRow.textContent).toContain('NAME_RESOLUTION');
    fireEvent.click(pilotRow);
    expect(onShowSource).toHaveBeenCalledWith({ file: 'b_system.sysml', line: 17, column: 20, endLine: 17, endColumn: 20 });
    expect(Array.from(rows).some((r) => r.textContent!.includes('Viewer extraction'))).toBe(true);
    expect(screen.getByTestId('pilot-status-label').textContent).toBe('INVALID');
    expect(screen.getByTestId('pilot-status').textContent).toContain('SysML v2 Pilot Implementation 0.62.0 (2026-08)');
    // engine filter: hide the Pilot rows
    fireEvent.click(screen.getByRole('button', { name: /^SysML v2 Pilot 1/ }));
    expect(screen.queryByText(/Couldn't resolve reference/)).toBeNull();
    expect(screen.getByText("mismatched input ';'")).toBeTruthy();
  });

  it('never presents a failed, missing or outdated validation as valid', () => {
    expect(pilotLabel(status(null))).toEqual({ text: 'running…', cls: 'info' });
    expect(pilotLabel(status(null, 'Validation service error (502)'))).toEqual({ text: 'unreachable', cls: 'error' });
    expect(pilotLabel(status(pilotState({ tool: 'pilot', status: 'VALID', reason: 'ok' })))).toEqual({ text: 'VALID', cls: 'ok' });
    expect(pilotLabel(status(pilotState({ tool: 'pilot', status: 'VALID', reason: 'ok' }, { current: false, stale: true, state: 'running' }))).text)
      .toBe('VALID (re-running…)');
    expect(pilotLabel(status(pilotState({ tool: 'pilot', status: 'VALID', reason: 'ok' }, { current: false, stale: true }))).text).toBe('VALID (outdated)');
    expect(pilotLabel(status(pilotState({ tool: 'pilot', status: 'TOOL_ERROR', reason: 'JAVA_NOT_FOUND' })))).toEqual({ text: 'TOOL_ERROR', cls: 'error' });
    expect(pilotLabel(status(pilotState({ tool: 'pilot', status: 'VALIDATION_NOT_COMPLETED', reason: 'TIMEOUT' })))).toEqual({ text: 'VALIDATION_NOT_COMPLETED', cls: 'warning' });
    expect(pilotLabel(status(pilotState({ tool: 'pilot', status: 'NOT_RUN', reason: 'NO_MODEL_FILES' })))).toEqual({ text: 'NOT_RUN', cls: 'info' });
  });

  it('shows an infrastructure failure of the Pilot with its reason and output', () => {
    const result: PilotResult = { tool: 'pilot', status: 'TOOL_ERROR', reason: 'RUNNER_CRASHED: exit 1, no result written', stderrTail: ['Exception in thread "main"'] };
    const rerun = vi.fn();
    render(<DiagnosticsPanel index={example()} pilot={{ state: pilotState(result), error: null, rerun }} onSelect={() => {}} onShowSource={() => {}} onClose={() => {}} />);
    expect(screen.getByTestId('pilot-status-label').textContent).toBe('TOOL_ERROR');
    expect(screen.getByText('RUNNER_CRASHED: exit 1, no result written')).toBeTruthy();
    expect(screen.getByText('Exception in thread "main"')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Re-run' }));
    expect(rerun).toHaveBeenCalled();
  });
});

describe('App', () => {
  const validPilot = async () => pilotState({ tool: 'pilot', status: 'VALID', reason: 'official parsing, linking and semantic validation completed without errors', pilot: PILOT, files: [], counts: { errors: 0, warnings: 0, infos: 0 } });

  it('shows a SysML view as a diagram of what it exposes and filters, and opens views from the explorer', async () => {
    render(
      <ReactFlowProvider>
        <App loader={async () => multiModel()} pilotLoader={validPilot} />
      </ReactFlowProvider>,
    );
    await screen.findByText('Model Explorer');
    fireEvent.click(screen.getByRole('button', { name: 'Views' }));
    const select = screen.getByLabelText('View') as HTMLSelectElement;
    expect([...select.options].map((o) => o.value)).toEqual(['Beh::flyView', 'Beh::modesView']);
    expect(screen.getByTestId('view-summary').textContent).toBe(
      'expose Fly::* · render asInterconnectionDiagram · filter @SysML::ActionUsage — 3 element(s)');
    await waitFor(() => expect(screen.getByTestId('node-Beh::Fly::takeoff')).toBeTruthy(), { timeout: 5000 });
    expect(screen.queryByTestId('node-Beh::Modes::Off')).toBeNull();

    // double-click a view in the explorer: it opens in the Views tab, and the inspector shows what it exposes
    fireEvent.click(screen.getByRole('button', { name: 'Structure' }));
    fireEvent.doubleClick(screen.getByTestId('tree-Beh::modesView'));
    await waitFor(() => expect(screen.getByTestId('node-Beh::Modes::Off')).toBeTruthy(), { timeout: 5000 });
    expect((screen.getByLabelText('View') as HTMLSelectElement).value).toBe('Beh::modesView');
    const insp = screen.getByTestId('inspector');
    expect(within(insp).getByTestId('view-exposes').textContent).toBe('expose Modes::**');
    expect(within(insp).getByTestId('view-members').textContent).toBe('2 element(s)');
  });

  it('loads the model, renders the structure diagram and inspects a clicked element', async () => {
    // like the real fetch, every (re)load yields a new model object
    const loader = vi.fn(async (): Promise<IRModel> => exampleModel());
    const pilotLoader = vi.fn(validPilot);
    render(
      <ReactFlowProvider>
        <App loader={loader} pilotLoader={pilotLoader} />
      </ReactFlowProvider>,
    );
    await screen.findByText('Model Explorer');
    await waitFor(() => expect(screen.getByTestId('node-StationSystem::station')).toBeTruthy(), { timeout: 5000 });
    expect(screen.getByTestId('node-StationSystem::station::power')).toBeTruthy();

    // select in the explorer -> inspector shows it
    fireEvent.click(screen.getByTestId('tree-StationStructure::PowerSupply'));
    const insp = screen.getByTestId('inspector');
    expect(within(insp).getByText('PowerSupply', { selector: 'h2' })).toBeTruthy();
    expect(within(insp).getByText('PartDefinition')).toBeTruthy();

    // the official validation status is shown next to the IR diagnostics
    await waitFor(() => expect(screen.getByTestId('pilot-badge').textContent).toBe('Pilot VALID'));

    // reload re-requests the model with refresh, and the validation state for the new model
    const calls = pilotLoader.mock.calls.length;
    await act(async () => {
      fireEvent.click(screen.getByText(/Reload model/));
    });
    expect(loader).toHaveBeenLastCalledWith(true);
    await waitFor(() => expect(pilotLoader.mock.calls.length).toBeGreaterThan(calls));

    // switch views
    fireEvent.click(screen.getByRole('button', { name: 'Requirements' }));
    fireEvent.click(screen.getByRole('button', { name: 'Table' }));
    expect(screen.getByTestId('req-table').querySelectorAll('tbody tr')).toHaveLength(7);
    // no excluded feature is offered
    expect(screen.queryByRole('button', { name: /3D|Assembly|Agent/ })).toBeNull();
  });

  it('opens the diagnostics automatically for a syntax error and shows it with its engine', async () => {
    render(
      <ReactFlowProvider>
        <App loader={async () => brokenModel()} pilotLoader={validPilot} />
      </ReactFlowProvider>,
    );
    const drawer = await screen.findByLabelText('Diagnostics');
    const row = within(drawer).getByText("mismatched input ';'").closest('tr')!;
    expect(row.textContent).toContain('ANTLR parser');
    expect(row.textContent).toContain('bad.sysml:3:18');
  });

  it('reports a backend failure instead of rendering an empty model', async () => {
    render(
      <ReactFlowProvider>
        <App loader={async () => { throw new Error('connection refused'); }} pilotLoader={validPilot} />
      </ReactFlowProvider>,
    );
    expect(await screen.findByText('Cannot load the SysML v2 model')).toBeTruthy();
    expect(screen.getByText('connection refused')).toBeTruthy();
  });
});
