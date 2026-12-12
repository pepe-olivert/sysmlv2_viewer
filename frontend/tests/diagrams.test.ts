import { describe, expect, it } from 'vitest';
import { buildBehavior } from '../src/diagrams/behavior';
import { buildConnections, connectionContexts, portDirection } from '../src/diagrams/connections';
import { buildPackages } from '../src/diagrams/packages';
import { buildRequirements, dependencyLabel, requirementRows, requirementTraces, traceSemantics } from '../src/diagrams/requirements';
import { buildStructure, DEFAULT_STRUCTURE_OPTIONS, defaultStructureRoot } from '../src/diagrams/structure';
import { buildView, viewUsages } from '../src/diagrams/views';
import { ModelIndex } from '../src/model/ModelIndex';
import { example, fixtureLibrary, multi, releaseModel } from './helpers';

const STATION = 'StationSystem::station';

describe('structure diagram (example)', () => {
  const index = example();
  const opts = { ...DEFAULT_STRUCTURE_OPTIONS, rootId: STATION, defaultDepth: 1 };

  it('uses the real system root', () => {
    expect(defaultStructureRoot(index)).toBe(STATION);
  });

  it('shows the station and its seven parts', () => {
    const g = buildStructure(index, opts);
    const root = g.nodes.find((n) => n.id === STATION)!;
    expect(root.subtitle).toContain('WeatherStation');
    const children = g.edges.filter((e) => e.source === root.id && e.kind === 'composition').map((e) => g.nodes.find((n) => n.id === e.target)!.title);
    expect(children.sort()).toEqual(['controller', 'display', 'enclosure', 'humidity', 'power', 'pressure', 'temperature']);
  });

  it('distinguishes definitions from usages and marks inherited features', () => {
    const g = buildStructure(index, { ...opts, showDefinitions: true });
    const controller = g.nodes.find((n) => n.elementId === 'StationStructure::WeatherStation::controller')!;
    expect(controller.variant).toBe('usage');
    expect(controller.inherited).toBe(true);
    const def = g.nodes.find((n) => n.id === 'def:StationStructure::WeatherStation')!;
    expect(def.variant).toBe('definition');
    expect(g.edges.some((e) => e.kind === 'typing' && e.target === def.id)).toBe(true);
  });

  it('shows attribute values and ports from the model', () => {
    const g = buildStructure(index, opts);
    const power = g.nodes.find((n) => n.elementId === 'StationSystem::station::power')!;
    const rows = power.compartments!.flatMap((c) => c.rows.map((r) => r.text));
    expect(rows).toContain(':>> capacity_Wh : Real = 40.0'); // redefines PowerSupply::capacity_Wh, typed ScalarValues::Real
    expect(rows.some((r) => r.includes('outlet : PowerOutPort'))).toBe(true);
    const humidity = g.nodes.find((n) => n.elementId === 'StationSystem::station::humidity')!;
    const hrows = humidity.compartments!.flatMap((c) => c.rows.map((r) => r.text));
    expect(hrows).toContain(':>> samplingPeriod_s : Real = 30.0'); // redefines the attribute inherited from Sensor
  });

  it('expands and collapses subsystems', () => {
    const collapsed = buildStructure(index, opts);
    const ctrl = collapsed.nodes.find((n) => n.elementId === 'StationStructure::WeatherStation::controller')!;
    expect(ctrl.expandable).toBe(true);
    expect(ctrl.expanded).toBe(false);
    expect(collapsed.nodes.some((n) => n.title === 'mcu')).toBe(false);
    const expanded = buildStructure(index, { ...opts, expandState: { [ctrl.id]: true } });
    const leaves = expanded.nodes.filter((n) => n.id.startsWith(`${ctrl.id}/`)).map((n) => n.title);
    expect(leaves.sort()).toEqual(['clock', 'mcu']);
  });

  it('definition mode shows part definitions and typed compositions', () => {
    const g = buildStructure(index, { ...opts, mode: 'definition' });
    const titles = g.nodes.map((n) => n.title);
    for (const d of ['WeatherStation', 'PowerSupply', 'Controller', 'TemperatureSensor', 'HumiditySensor', 'PressureSensor', 'Display', 'Enclosure']) expect(titles).toContain(d);
    expect(g.edges.filter((e) => e.source === 'StationStructure::WeatherStation' && e.kind === 'composition')).toHaveLength(7);
  });
});

describe('standard library elements (example)', () => {
  const index = example();

  it('resolves Real to the library identity without adding library elements to the model', () => {
    expect(index.isLibrary('ScalarValues::Real')).toBe(true);
    expect(index.get('ScalarValues::Real')!.kind).toBe('DataType');
    expect(index.get('ScalarValues::Real')!.owningPackage).toBe('ScalarValues');
    expect(index.typeLabel('StationStructure::PowerSupply::capacity_Wh')).toBe('Real');
    expect(index.types('StationSystem::station::power::capacity_Wh').map((t) => t.id)).toEqual(['ScalarValues::Real']);
    expect(index.roots.some((r) => index.isLibrary(r.id))).toBe(false);
    expect(index.model.elements.some((e) => e.id.startsWith('ScalarValues'))).toBe(false);
  });

  it('keeps library types out of structure diagrams', () => {
    const g = buildStructure(index, { ...DEFAULT_STRUCTURE_OPTIONS, rootId: STATION, showDefinitions: true });
    expect(g.nodes.some((n) => n.elementId && index.isLibrary(n.elementId))).toBe(false);
  });
});

describe('connections diagram (example)', () => {
  const index = example();

  it('offers the system root as the first context', () => {
    expect(connectionContexts(index)[0]).toBe(STATION);
  });

  it('draws exactly the modeled connections, interfaces and flows between ports', () => {
    const g = buildConnections(index, STATION);
    expect(g.edges.map((e) => e.kind).sort()).toEqual([...Array(7).fill('connection'), 'flow', 'interface', 'interface']);
    expect(g.edges.every((e) => e.sourcePort && e.targetPort)).toBe(true);
    expect(g.notices.filter((n) => n.includes('could not be drawn'))).toHaveLength(0);
  });

  it('maps inherited connector ends onto the redefining parts of the station', () => {
    const g = buildConnections(index, STATION);
    const e = g.edges.find((x) => x.sourcePort?.endsWith('::StationStructure::PowerSupply::outlet') && x.targetPort?.includes('controller'))!;
    expect(e.source).toBe('part:StationSystem::station::power');
    expect(e.target).toBe('part:StationStructure::WeatherStation::controller');
  });

  it('attaches ports to the correct parts with modeled directions', () => {
    const g = buildConnections(index, STATION);
    const ctrl = g.nodes.find((n) => n.id === 'part:StationStructure::WeatherStation::controller')!;
    expect(ctrl.ports!.map((p) => p.label).sort()).toEqual(['displayOut', 'humidityIn', 'pressureIn', 'supply', 'temperatureIn']);
    expect(portDirection(index, 'StationStructure::Controller::displayOut')).toBe('out');
    expect(portDirection(index, 'StationStructure::Controller::supply')).toBe('in');
    expect(ctrl.ports!.find((p) => p.label === 'supply')!.side).toBe('WEST');
  });

  it('does not invent connections for an element without connectors', () => {
    const g = buildConnections(index, 'StationStructure::PowerSupply');
    expect(g.edges).toHaveLength(0);
  });
});

describe('connections diagram (fixtures)', () => {
  it('distinguishes connection, flow and interface edges and reports unresolved ones', () => {
    const index = multi();
    const g = buildConnections(index, 'Sys::Vehicle');
    expect(g.edges.map((e) => e.kind).sort()).toEqual(['connection', 'flow', 'interface']);
    expect(g.edges.find((e) => e.kind === 'flow')!.label).toContain('of Fuel');
    const broken = buildConnections(index, 'Sys::Broken');
    expect(broken.edges).toHaveLength(0);
    expect(broken.notices.join('\n')).toMatch(/could not be drawn/);
  });
});

describe('requirements diagram', () => {
  it('shows requirement definitions and usages without inventing satisfaction', () => {
    const index = example();
    const g = buildRequirements(index, { groupByPackage: true });
    expect(g.nodes.filter((n) => n.variant === 'requirement')).toHaveLength(7);
    expect(g.edges.filter((e) => e.kind === 'typing')).toHaveLength(3);
    // every satisfy edge is an explicit IR relationship of that type; the example plans no verification
    const sat = g.edges.filter((e) => e.kind === 'satisfy');
    expect(sat).toHaveLength(3);
    for (const e of sat) expect(index.relById.get(e.relationshipIds[0])!.type).toBe('Satisfy');
    expect(g.edges.filter((e) => e.kind === 'verify')).toHaveLength(0);
    expect(g.notices.join(' ')).toMatch(/3 «satisfy» edge\(s\): Satisfaction claim: .* not verification evidence/);
    const mass = g.nodes.find((n) => n.elementId === 'StationRequirements::MassLimit')!;
    expect(mass.badges![0]).toEqual({ text: 'WS-004', tone: 'id' });
    expect(mass.text).toMatch(/^The mass of the station shall not exceed 2\.5 kg/);
  });

  it('builds the requirement table from the model', () => {
    const rows = requirementRows(example());
    const row = rows.find((r) => r.id === 'StationSystem::massLimit')!;
    expect(row.reqId).toBe('WS-004');
    expect(row.definedBy).toEqual(['StationRequirements::MassLimit']);
    expect(row.satisfiedBy).toEqual([STATION]);
    expect(row.verifiedBy).toEqual([]);
  });

  it('labels traceability constructs as claims or planned verification, never as evidence', () => {
    expect(traceSemantics('Satisfy')!.kind).toBe('claim');
    expect(traceSemantics('SatisfyRequirementUsage')!.kind).toBe('claim');
    expect(traceSemantics('Verify')!.kind).toBe('planned');
    expect(traceSemantics('VerificationCaseDefinition')!.kind).toBe('planned');
    expect(traceSemantics('PartUsage')).toBeNull();
    const t = requirementTraces(example(), 'StationRequirements::MassLimit'); // definition: found through its usage
    expect(t.claims.map((r) => r.source)).toEqual([STATION]);
    expect(t.planned).toEqual([]);
    expect(requirementTraces(example(), 'StationRequirements::SamplingPeriod')).toEqual({ claims: [], planned: [] });
  });

  it('labels a dependency with its prefix metadata (#refinement dependency)', () => {
    const rel = (attributes?: Record<string, unknown>) =>
      ({ id: 'd', type: 'Dependency', status: 'resolved', attributes }) as unknown as Parameters<typeof dependencyLabel>[0];
    expect(dependencyLabel(rel())).toBe('«dependency»');
    expect(dependencyLabel(rel({ metadata: ['refinement'] }))).toBe('«refinement»');
    expect(dependencyLabel(rel({ metadata: ['ModelingMetadata::Refinement'] }))).toBe('«Refinement»');
    expect(dependencyLabel(rel({ metadata: ['refinement', "'my tag'"] }))).toBe('«refinement, my tag»');
  });

  it('draws explicit satisfy and verify relationships separately', () => {
    const g = buildRequirements(multi(), { groupByPackage: false });
    expect(g.edges.find((e) => e.kind === 'satisfy')).toMatchObject({ source: 'Reqs::v1', target: 'Reqs::massReq' });
    expect(g.edges.find((e) => e.kind === 'verify')).toMatchObject({ source: 'Reqs::MassTest', target: 'Reqs::massReq' });
    expect(g.nodes.find((n) => n.elementId === 'Reqs::MassReq')!.badges![0]).toEqual({ text: 'R1', tone: 'id' });
  });
});

describe('behavior diagram', () => {
  it('draws the modeled transitions and successions of the example', () => {
    const g = buildBehavior(example());
    const transitions = g.edges.filter((e) => e.kind === 'transition').map((e) => [e.source, e.target, e.label]);
    const M = 'StationBehavior::StationModes::';
    expect(transitions).toContainEqual([`${M}Off`, `${M}Measuring`, 'powerOn: StartCommand']);
    expect(transitions).toContainEqual([`${M}Measuring`, `${M}Fault`, 'failure: FaultSignal']);
    expect(transitions).toHaveLength(4);
    const C = 'StationBehavior::MeasurementCycle::';
    const succ = g.edges.filter((e) => e.kind === 'succession').map((e) => [e.source, e.target]);
    expect(succ).toEqual([[`${C}wakeUp`, `${C}acquire`], [`${C}acquire`, `${C}publish`], [`${C}publish`, `${C}sleep`]]);
    expect(g.edges.some((e) => e.kind === 'initial' && e.target === `${M}Off`)).toBe(true);
  });

  it('draws modeled transitions and successions', () => {
    const g = buildBehavior(multi());
    const transitions = g.edges.filter((e) => e.kind === 'transition').map((e) => [e.source, e.target, e.label]);
    expect(transitions).toContainEqual(['Beh::Modes::Off', 'Beh::Modes::On', 'StartSignal']);
    expect(transitions).toContainEqual(['Beh::Modes::On', 'Beh::Modes::Off', 'onToOff: StopSignal']);
    expect(g.edges.some((e) => e.kind === 'succession' && e.source === 'Beh::Fly::takeoff' && e.target === 'Beh::Fly::cruise')).toBe(true);
    expect(g.edges.some((e) => e.kind === 'initial' && e.target === 'Beh::Modes::Off')).toBe(true);
  });
});

describe('view diagrams (multi fixture: flyView, modesView)', () => {
  it('lists the view usages of the model', () => {
    expect(viewUsages(multi()).map((v) => v.id)).toEqual(['Beh::flyView', 'Beh::modesView']);
  });

  it('draws exactly the exposed and filtered actions with their successions', () => {
    const g = buildView(multi(), 'Beh::flyView');
    const boxes = g.nodes.filter((n) => n.variant !== 'pseudo').map((n) => n.id);
    expect(boxes).toEqual(['Beh::Fly::takeoff', 'Beh::Fly::cruise', 'Beh::Fly::land']);
    const succ = g.edges.filter((e) => e.kind === 'succession').map((e) => [e.source, e.target]);
    expect(succ).toEqual([['Beh::Fly::takeoff', 'Beh::Fly::cruise'], ['Beh::Fly::cruise', 'Beh::Fly::land']]);
    // 'first start; then action takeoff;' -> start pseudo node of Fly (Fly itself is not shown: the view exposes its members)
    expect(g.edges.find((e) => e.kind === 'initial')).toMatchObject({ source: 'start:Beh::Fly', target: 'Beh::Fly::takeoff' });
    expect(g.notices).toEqual([]);
  });

  it('draws the states of a recursive expose with their transitions', () => {
    const g = buildView(multi(), 'Beh::modesView');
    expect(g.nodes.filter((n) => n.variant !== 'pseudo').map((n) => n.id)).toEqual(['Beh::Modes::Off', 'Beh::Modes::On']);
    const transitions = g.edges.filter((e) => e.kind === 'transition').map((e) => [e.source, e.target, e.label]);
    expect(transitions).toEqual([['Beh::Modes::Off', 'Beh::Modes::On', 'StartSignal'], ['Beh::Modes::On', 'Beh::Modes::Off', 'onToOff: StopSignal']]);
    expect(g.edges.some((e) => e.kind === 'initial' && e.target === 'Beh::Modes::Off')).toBe(true);
    // no rendering declared: the default interconnection drawing, no notice
    expect(g.notices).toEqual([]);
  });

  it('nests members in the member that owns them, draws connectors as edges at ports and reports what it cannot apply', () => {
    // a view exposing 'Sys::Vehicle::**' (members set directly: the fixture's views are behavioural)
    const model: ReturnType<typeof multi>['model'] = JSON.parse(JSON.stringify(multi().model));
    const V = 'Sys::Vehicle';
    const members = [V, ...model.elements.filter((e) => e.owner === V).map((e) => e.id)];
    model.elements.find((e) => e.id === 'Beh::flyView')!.details!.view = {
      rendering: 'Views::asElementTable', exposes: [], members,
      filters: [{ text: '@Safety', declaredIn: 'Beh::flyView', supported: false, reason: 'not a metaclass' }] };
    const g = buildView(new ModelIndex(model), 'Beh::flyView');
    expect(g.nodes.find((n) => n.id === V)!.variant).toBe('group');
    expect(g.nodes.filter((n) => n.parent === V).map((n) => n.id)).toEqual([`${V}::engine`, `${V}::tank`, `${V}::wheels`]);
    // connection, flow and interface usages are edges between the ports they connect, not boxes
    expect(g.nodes.some((n) => /Connection|Flow|Interface/.test(n.stereotype ?? ''))).toBe(false);
    const wires = g.edges.map((e) => [e.kind, e.source, e.target, e.sourcePort?.split('::').pop(), e.targetPort?.split('::').pop()]);
    expect(wires).toEqual(expect.arrayContaining([
      ['connection', `${V}::tank`, `${V}::engine`, 'fuelOut', 'fuelIn'],
      ['flow', `${V}::tank`, `${V}::engine`, 'fuelOut', 'fuelIn'],
      ['interface', `${V}::tank`, `${V}::engine`, 'fuelOut', 'fuelIn'],
    ]));
    expect(g.notices).toContain('Rendering Views::asElementTable is not supported; the view is drawn as an interconnection diagram.');
    expect(g.notices).toContain("Filter '@Safety' is not applied: not a metaclass.");
    expect(g.notices).toContain('This view exposes nothing.');
  });

  it('renders asTreeDiagram as boxes with composition edges', () => {
    const model: ReturnType<typeof multi>['model'] = JSON.parse(JSON.stringify(multi().model));
    const v = model.elements.find((e) => e.id === 'Beh::modesView')!;
    const details = v.details!.view as { rendering: string | null; members: string[] };
    details.rendering = 'Views::asTreeDiagram';
    details.members = ['Beh::Modes', ...details.members];
    const g = buildView(new ModelIndex(model), 'Beh::modesView');
    expect(g.nodes.every((n) => !n.parent)).toBe(true);
    expect(g.edges.map((e) => [e.kind, e.source, e.target])).toEqual([
      ['composition', 'Beh::Modes', 'Beh::Modes::Off'], ['composition', 'Beh::Modes', 'Beh::Modes::On']]);
  });
});

describe('packages diagram', () => {
  it('shows the example packages and the imports', () => {
    const g = buildPackages(example(), { showReferences: true });
    const imports = g.edges.filter((e) => e.kind === 'import').map((e) => `${e.source}->${e.target}`).sort();
    expect(imports).toEqual([
      'StationBehavior->StationTypes',
      'StationInterfaces->StationTypes',
      'StationRequirements->StationStructure',
      'StationStructure->ScalarValues', // import ScalarValues::Real
      'StationStructure->ScalarValues', // import ScalarValues::String (one edge per import statement)
      'StationStructure->StationInterfaces',
      'StationStructure->StationTypes',
      'StationSystem->StationBehavior',
      'StationSystem->StationRequirements',
      'StationSystem->StationStructure',
      'StationTypes->ScalarValues',
      'StationTypes->ScalarValues',
    ]);
    // only the referenced standard-library package appears, as an external node
    const libNodes = g.nodes.filter((n) => n.variant === 'library');
    expect(libNodes.map((n) => n.id)).toEqual(['ScalarValues']);
    expect(libNodes[0].subtitle).toBe(`SysML v2 standard library ${fixtureLibrary().release}`);
    expect(g.edges.find((e) => e.id === 'refs:StationStructure=>ScalarValues')!.label).toBe('uses: 6 FeatureTyping');
  });
});

describe('earlier grammar releases remain displayable', () => {
  it('renders flows of either metamodel release (FlowConnectionUsage in 2024-04.1, FlowUsage in 2026-08)', () => {
    for (const model of [releaseModel('2024-04.1', 'multi-ir.json'), multi().model]) {
      const index = new ModelIndex(model);
      expect(connectionContexts(index)).toContain('Sys::Vehicle');
      const g = buildConnections(index, 'Sys::Vehicle');
      expect(g.edges.some((e) => e.kind === 'flow')).toBe(true);
    }
  });
});
