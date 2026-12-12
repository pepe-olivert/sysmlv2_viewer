import { isRequirement, requirementTraces, traceSemantics } from '../diagrams/requirements';
import { kindLabel, type ModelIndex } from '../model/ModelIndex';
import { viewDetails, type IRRelationship, type SourceLocation } from '../model/types';
import { ElementIcon } from './ModelExplorer';

interface Props {
  index: ModelIndex;
  selectedId: string | null;
  onSelect(id: string): void;
  onShowSource(loc: SourceLocation): void;
  onCopy(text: string): void;
}

function Status({ s }: { s: string }) {
  return <span className={`status ${s === 'n/a' ? 'na' : s}`}>{s}</span>;
}

function Location({ loc, onShowSource, onCopy }: { loc: SourceLocation; onShowSource: Props['onShowSource']; onCopy: Props['onCopy'] }) {
  const text = `${loc.file}:${loc.line}:${loc.column}`;
  return (
    <div className="loc">
      <span className="mono">{text}</span>
      <button className="btn small" onClick={() => onShowSource(loc)} title="Show the source file at this line">
        View source
      </button>
      <button className="btn small" onClick={() => onCopy(text)} title="Copy file:line:column">
        Copy
      </button>
    </div>
  );
}

function Ref({ index, id, onSelect }: { index: ModelIndex; id: string | null | undefined; onSelect(id: string): void }) {
  if (!id) return <span>—</span>;
  const el = index.get(id);
  if (!el) return <span className="mono">{id}</span>;
  return (
    <button className="link" onClick={() => onSelect(id)} title={el.qualifiedName ?? el.id}>
      {el.name ?? index.label(id)}
    </button>
  );
}

function TraceNote({ kindOrType }: { kindOrType: string }) {
  const t = traceSemantics(kindOrType);
  if (!t) return null;
  return (
    <section>
      <div className={`ext trace-${t.kind}`} data-testid="trace-semantics"><small>{t.note}</small></div>
    </section>
  );
}

function RequirementTraces({ index, id, onSelect }: { index: ModelIndex; id: string; onSelect(id: string): void }) {
  const { claims, planned } = requirementTraces(index, id);
  const list = (rs: IRRelationship[]) =>
    rs.length ? rs.map((r) => <div key={r.id}><Ref index={index} id={r.source} onSelect={onSelect} /> <button className="link" style={{ fontSize: 11 }} onClick={() => onSelect(`rel:${r.id}`)}>details</button></div>)
      : <span style={{ color: 'var(--text-3)' }}>none in the model</span>;
  return (
    <section data-testid="requirement-traces">
      <h3>Traceability</h3>
      <dl className="kv">
        <dt>Satisfaction claims</dt><dd>{list(claims)}</dd>
        <dt>Planned verification</dt><dd>{list(planned)}</dd>
        <dt>Executed evidence</dt><dd style={{ fontSize: 12 }}>not part of the SysML model</dd>
      </dl>
    </section>
  );
}

function RelationshipItem({ index, r, selfId, onSelect }: { index: ModelIndex; r: IRRelationship; selfId: string; onSelect(id: string): void }) {
  const outgoing = r.source === selfId || (r.owner === selfId && r.source !== selfId && r.target !== selfId);
  const other = r.source === selfId ? r.target : r.target === selfId ? r.source : null;
  const otherRef = r.source === selfId ? r.targetRef : r.sourceRef;
  return (
    <li>
      <span className="rt">
        {r.type} {outgoing ? '→' : '←'} <Status s={r.status} />
      </span>
      {other ? (
        <Ref index={index} id={other} onSelect={onSelect} />
      ) : r.owner === selfId && (r.sourceRef || r.targetRef) ? (
        <span className="mono">
          {r.sourceRef?.text ?? index.label(r.source ?? '')} → {r.targetRef?.text ?? index.label(r.target ?? '')}
        </span>
      ) : (
        <span className="mono">{otherRef?.text ?? '—'}</span>
      )}
      {r.message && <span className="msg">{r.message}</span>}
      <button className="link" style={{ fontSize: 11 }} onClick={() => onSelect(`rel:${r.id}`)}>
        details
      </button>
    </li>
  );
}

export function Inspector({ index, selectedId, onSelect, onShowSource, onCopy }: Props) {
  if (selectedId?.startsWith('rel:')) {
    const r = index.relById.get(selectedId.slice(4));
    if (r) return <RelationshipInspector index={index} r={r} onSelect={onSelect} onShowSource={onShowSource} onCopy={onCopy} />;
  }
  if (index.isLibrary(selectedId)) {
    return <LibraryInspector index={index} id={selectedId!} onSelect={onSelect} onShowSource={onShowSource} onCopy={onCopy} />;
  }
  const el = index.get(selectedId);
  if (!el) {
    const lib = index.model.libraries?.[0];
    const s = index.model.summary;
    return (
      <aside className="panel right" aria-label="Inspector">
        <div className="panel-head">Inspector</div>
        <div className="panel-body insp">
          <p className="empty" style={{ padding: 0 }}>Select an element in the explorer or a diagram.</p>
          <section>
            <h3>Model</h3>
            <dl className="kv">
              <dt>Name</dt><dd>{index.model.model.name}</dd>
              <dt>Files</dt><dd>{s.filesParsed} / {s.filesDiscovered} parsed</dd>
              <dt>Elements</dt><dd>{s.elements}</dd>
              <dt>Relationships</dt><dd>{s.relationships} ({s.relationshipsResolved} resolved, {s.relationshipsUnresolved} not)</dd>
              <dt>System roots</dt>
              <dd>{s.systemRoots.length ? s.systemRoots.map((r) => <div key={r}><Ref index={index} id={r} onSelect={onSelect} /></div>) : '—'}</dd>
              <dt>Std. library</dt>
              <dd>{lib ? `${lib.status}${lib.release ? ` · release ${lib.release}` : ''}${lib.files ? ` · ${lib.files} files` : ''}` : 'not reported'}</dd>
              <dt>Schema</dt><dd className="mono">{index.model.schemaVersion}</dd>
              <dt>Parser</dt><dd style={{ fontSize: 11 }}>{String(index.model.generator.parser.name)} · {String(index.model.generator.parser.grammar)} · ANTLR {String(index.model.generator.parser.antlrRuntime)}</dd>
            </dl>
          </section>
        </div>
      </aside>
    );
  }

  const rels = index.related(el.id);
  const typedBy = el.derived?.typedBy ?? [];
  const effTypes = (el.derived?.effectiveTypes ?? []).filter((t) => !typedBy.includes(t));
  const feats = index.effectiveFeatures(el.id);
  const redefines = index.outgoing(el.id, 'Redefinition');
  const catalog = index.catalogByElement.get(el.id);
  const diags = index.diagnosticsByElement.get(el.id) ?? [];
  const modifiers = Object.entries(el.modifiers ?? {});
  const details = el.details ?? {};
  const view = viewDetails(el);

  return (
    <aside className="panel right" aria-label="Inspector">
      <div className="panel-head">Inspector</div>
      <div className="panel-body insp" data-testid="inspector">
        <h2>
          <ElementIcon el={el} /> {el.name ?? index.label(el.id)}
        </h2>
        <div className="kind">
          <span>{el.kind}</span>·<span>{el.category}</span>·<Status s={el.resolution} />
          {el.shortName && <span className="badge id">{el.shortName}</span>}
        </div>
        <TraceNote kindOrType={el.kind} />
        {isRequirement(el) && <RequirementTraces index={index} id={el.id} onSelect={onSelect} />}

        <section>
          <dl className="kv">
            <dt>Qualified</dt>
            <dd className="mono">{el.qualifiedName ?? '(anonymous)'}</dd>
            <dt>ID</dt>
            <dd className="mono">{el.id}</dd>
            <dt>Keyword</dt>
            <dd className="mono">{kindLabel(el)}</dd>
            <dt>Owner</dt>
            <dd><Ref index={index} id={el.owner} onSelect={onSelect} /></dd>
            <dt>Package</dt>
            <dd><Ref index={index} id={el.owningPackage} onSelect={onSelect} /></dd>
            {!!redefines.length && (<><dt>Redefines</dt><dd>{redefines.map((r) => <div key={r.id}>{r.target ? <Ref index={index} id={r.target} onSelect={onSelect} /> : <span className="mono">{r.targetRef?.text}</span>} <span className="mono" style={{ color: 'var(--text-3)' }}>{index.get(r.target)?.qualifiedName ?? ''}</span>{r.status !== 'resolved' && <> <Status s={r.status} /></>}</div>)}</dd></>)}
            {el.details?.nameSource === 'redefinition' && (<><dt>Name</dt><dd style={{ fontSize: 12 }}>implicit — taken from the redefined feature</dd></>)}
            {!!typedBy.length && (<><dt>Defined by</dt><dd>{typedBy.map((t) => <div key={t}><Ref index={index} id={t} onSelect={onSelect} /></div>)}</dd></>)}
            {!!effTypes.length && (<><dt>Typed via</dt><dd>{effTypes.map((t) => <div key={t}><Ref index={index} id={t} onSelect={onSelect} /> <small>(inherited)</small></div>)}</dd></>)}
            {el.multiplicity && (<><dt>Multiplicity</dt><dd className="mono">{el.multiplicity.text}</dd></>)}
            {el.value && (<><dt>Value</dt><dd className="mono">{el.value.operator} {el.value.expression}{el.value.literal ? ` (${el.value.literal.type})` : ''}</dd></>)}
            {!!modifiers.length && (<><dt>Modifiers</dt><dd className="mono">{modifiers.map(([k, v]) => (v === true ? k : `${k}=${v}`)).join(', ')}</dd></>)}
            {Array.isArray(details.metadataKeywords) && !!details.metadataKeywords.length && (<><dt>Metadata</dt><dd className="mono" data-testid="metadata-keywords">{details.metadataKeywords.map((m) => `#${String(m)}`).join(' ')}</dd></>)}
            {view && (
              <>
                <dt>Exposes</dt>
                <dd className="mono" data-testid="view-exposes">{view.exposes.length ? view.exposes.map((id) => <div key={id}>{String(index.relById.get(id)?.attributes?.text ?? id)}</div>) : '—'}</dd>
                <dt>Render</dt>
                <dd className="mono">{view.rendering ?? '—'}</dd>
                {!!view.filters.length && (<><dt>Filters</dt><dd className="mono">{view.filters.map((f) => <div key={`${f.declaredIn}:${f.text}`}>filter {f.text}{f.supported ? '' : <small> (not applied: {f.reason})</small>}</div>)}</dd></>)}
                <dt>Shows</dt>
                <dd data-testid="view-members">{view.members.length} element(s)</dd>
              </>
            )}
            {typeof details.payload === 'object' && details.payload && (<><dt>Payload</dt><dd className="mono">{String((details.payload as { text: string }).text)}</dd></>)}
            {['trigger', 'guard', 'effect'].filter((k) => details[k]).map((k) => (<span key={k} style={{ display: 'contents' }}><dt>{k}</dt><dd className="mono">{String(details[k])}</dd></span>))}
          </dl>
        </section>

        <section>
          <h3>Source</h3>
          <Location loc={el.location} onShowSource={onShowSource} onCopy={onCopy} />
          {el.inErrorRegion && <div className="msg" style={{ color: 'var(--warn)', fontSize: 12 }}>Extracted from a region with syntax errors.</div>}
        </section>

        {!!el.documentation?.length && (
          <section>
            <h3>Documentation</h3>
            {el.documentation.map((d, i) => <div key={i} className="doc">{d}</div>)}
          </section>
        )}
        {!!el.comments?.length && (
          <section>
            <h3>Comments</h3>
            {el.comments.map((d, i) => <div key={i} className="doc" style={{ borderLeftColor: 'var(--border-strong)' }}>{d}</div>)}
          </section>
        )}

        {catalog && (
          <section>
            <h3>External catalog</h3>
            <div className="ext" data-testid="catalog">
              <small>From {index.model.requirementCatalog?.label} — linked by element name, not part of the SysML model.</small>
              <dl className="kv">
                <dt>ID</dt><dd className="mono">{catalog.externalId}</dd>
                {Object.entries(catalog.fields).map(([k, v]) => (<span key={k} style={{ display: 'contents' }}><dt>{k.replace(/_/g, ' ')}</dt><dd>{String(v)}</dd></span>))}
              </dl>
            </div>
          </section>
        )}

        {!!feats.length && (
          <section>
            <h3>Features ({feats.length})</h3>
            <ul className="rel-list">
              {feats.map((f) => (
                <li key={f.el.id} style={{ flexDirection: 'row', gap: 6, alignItems: 'center' }}>
                  <ElementIcon el={f.el} />
                  <Ref index={index} id={f.el.id} onSelect={onSelect} />
                  <span className="mono" style={{ color: 'var(--text-3)' }}>{index.typeLabel(f.el.id) ? `: ${index.typeLabel(f.el.id)}` : ''}{f.el.value ? ` = ${f.el.value.expression}` : ''}</span>
                  {f.inheritedFrom && <small style={{ marginLeft: 'auto', color: 'var(--text-3)' }}>from {index.get(f.inheritedFrom)?.name}</small>}
                </li>
              ))}
            </ul>
          </section>
        )}

        {!feats.length && el.ownedElements.length > 0 && (
          <section>
            <h3>Owned elements ({el.ownedElements.length})</h3>
            <ul className="rel-list">
              {index.children(el.id).map((c) => (
                <li key={c.id} style={{ flexDirection: 'row', gap: 6, alignItems: 'center' }}>
                  <ElementIcon el={c} />
                  <Ref index={index} id={c.id} onSelect={onSelect} />
                  <small style={{ color: 'var(--text-3)' }}>{kindLabel(c)}</small>
                </li>
              ))}
            </ul>
          </section>
        )}

        <section>
          <h3>Relationships ({rels.length})</h3>
          {rels.length ? (
            <ul className="rel-list">{rels.map((r) => <RelationshipItem key={r.id} index={index} r={r} selfId={el.id} onSelect={onSelect} />)}</ul>
          ) : (
            <span style={{ color: 'var(--text-3)' }}>None</span>
          )}
        </section>

        {!!diags.length && (
          <section>
            <h3>Diagnostics ({diags.length})</h3>
            {diags.map((d, i) => (
              <div key={i} className="diag-item"><span className={`sev ${d.severity}`}>{d.severity}</span>{d.message}</div>
            ))}
          </section>
        )}
      </div>
    </aside>
  );
}

function RelationshipInspector({ index, r, onSelect, onShowSource, onCopy }: { index: ModelIndex; r: IRRelationship } & Omit<Props, 'index' | 'selectedId'>) {
  const path = (ids?: string[]) => ids?.map((id, i) => <span key={id}>{i > 0 && '.'}<Ref index={index} id={id} onSelect={onSelect} /></span>);
  return (
    <aside className="panel right" aria-label="Inspector">
      <div className="panel-head">Inspector</div>
      <div className="panel-body insp" data-testid="inspector">
        <h2>{r.type}</h2>
        <div className="kind"><span>relationship</span>·<Status s={r.status} /></div>
        <TraceNote kindOrType={r.type} />
        <section>
          <dl className="kv">
            <dt>ID</dt><dd className="mono">{r.id}</dd>
            <dt>Source</dt><dd>{r.sourcePath ? path(r.sourcePath) : <Ref index={index} id={r.source} onSelect={onSelect} />}{r.sourceRef && <div className="mono">as written: {r.sourceRef.text}</div>}</dd>
            <dt>Target</dt><dd>{r.targetPath ? path(r.targetPath) : <Ref index={index} id={r.target} onSelect={onSelect} />}{r.targetRef && <div className="mono">as written: {r.targetRef.text}{r.targetRef.conjugated ? ' (conjugated ~)' : ''}</div>}</dd>
            <dt>Declared in</dt><dd><Ref index={index} id={r.owner} onSelect={onSelect} /></dd>
            {r.candidates && (<><dt>Candidates</dt><dd>{r.candidates.map((c) => <div key={c}><Ref index={index} id={c} onSelect={onSelect} /></div>)}</dd></>)}
            {r.attributes && Object.entries(r.attributes).map(([k, v]) => (<span key={k} style={{ display: 'contents' }}><dt>{k}</dt><dd className="mono">{String(v)}</dd></span>))}
          </dl>
          {r.message && <p className="msg" style={{ color: 'var(--warn)' }}>{r.message}</p>}
        </section>
        <section>
          <h3>Source</h3>
          <Location loc={r.location} onShowSource={onShowSource} onCopy={onCopy} />
        </section>
      </div>
    </aside>
  );
}

function LibraryInspector({ index, id, onSelect, onShowSource, onCopy }: { index: ModelIndex; id: string } & Omit<Props, 'index' | 'selectedId'>) {
  const el = index.get(id)!;
  const lib = index.model.libraries?.[0];
  const users = index.incoming(id);
  return (
    <aside className="panel right" aria-label="Inspector">
      <div className="panel-head">Inspector</div>
      <div className="panel-body insp" data-testid="inspector">
        <h2>
          <ElementIcon el={el} /> {el.name ?? id}
        </h2>
        <div className="kind">
          <span>{el.kind}</span>·<span className="badge muted">standard library</span>
        </div>
        <section>
          <div className="ext" data-testid="library-origin">
            <small>
              External dependency: SysML v2 standard library{lib?.release ? ` release ${lib.release}` : ''}
              {lib?.commit ? ` (${lib.commit.slice(0, 10)})` : ''}. Not part of the model.
            </small>
            <dl className="kv">
              <dt>Qualified</dt><dd className="mono">{el.qualifiedName ?? id}</dd>
              <dt>Keyword</dt><dd className="mono">{kindLabel(el)}</dd>
              <dt>Owner</dt><dd><Ref index={index} id={el.owner} onSelect={onSelect} /></dd>
              {!!el.derived?.generals?.length && (<><dt>Specializes</dt><dd>{el.derived.generals.map((g) => <div key={g}><Ref index={index} id={g} onSelect={onSelect} /> <span className="mono" style={{ color: 'var(--text-3)' }}>{index.get(g)?.qualifiedName}</span></div>)}</dd></>)}
            </dl>
          </div>
        </section>
        <section>
          <h3>Source</h3>
          <Location loc={el.location} onShowSource={onShowSource} onCopy={onCopy} />
        </section>
        {!!el.documentation?.length && (
          <section>
            <h3>Documentation</h3>
            <div className="doc" style={{ borderLeftColor: 'var(--g-library)' }}>{el.documentation[0]}</div>
          </section>
        )}
        <section>
          <h3>Referenced by the model ({users.length})</h3>
          <ul className="rel-list">
            {users.map((r) => (
              <li key={r.id}>
                <span className="rt">{r.type} ← <Status s={r.status} /></span>
                <Ref index={index} id={r.source ?? r.owner} onSelect={onSelect} />
                <span className="mono" style={{ color: 'var(--text-3)' }}>as written: {r.targetRef?.text}</span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </aside>
  );
}
