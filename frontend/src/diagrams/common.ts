import { kindGroup, kindLabel, type ModelIndex } from '../model/ModelIndex';
import type { IRElement } from '../model/types';
import type { DCompartment, DNode, DRow } from './types';

export function stereotype(el: IRElement): string {
  return `«${kindLabel(el)}»`;
}

export function valueText(el: IRElement): string {
  if (!el.value) return '';
  const op = el.value.operator === '=' ? '=' : el.value.operator;
  return ` ${op} ${el.value.expression}`;
}

export function multiplicityText(el: IRElement): string {
  return el.multiplicity ? ` ${el.multiplicity.text}` : '';
}

export function featureRow(index: ModelIndex, el: IRElement, inherited: boolean): DRow {
  const type = index.typeLabel(el.id);
  const dir = typeof el.modifiers?.direction === 'string' ? `${el.modifiers.direction} ` : '';
  // SysML textual notation: ':>>' marks a feature that redefines an inherited one
  const redefines = index.outgoing(el.id, 'Redefinition').length ? ':>> ' : '';
  return {
    text: `${inherited ? '^' : ''}${dir}${redefines}${el.name ?? index.label(el.id)}${type ? ` : ${type}` : ''}${multiplicityText(el)}${valueText(el)}`,
    elementId: el.id,
    inherited,
  };
}

/** Attribute / port / item compartments from the element's effective features. */
export function featureCompartments(
  index: ModelIndex,
  elementId: string,
  opts: { attributes: boolean; ports: boolean; items?: boolean },
): DCompartment[] {
  const feats = index.effectiveFeatures(elementId);
  const out: DCompartment[] = [];
  const pick = (group: string) => feats.filter((f) => kindGroup(f.el.kind) === group);
  if (opts.attributes) {
    const rows = pick('attribute').map((f) => featureRow(index, f.el, !!f.inheritedFrom));
    if (rows.length) out.push({ title: 'attributes', rows });
  }
  if (opts.ports) {
    const rows = pick('port').map((f) => featureRow(index, f.el, !!f.inheritedFrom));
    if (rows.length) out.push({ title: 'ports', rows });
  }
  if (opts.items) {
    const rows = pick('item').map((f) => featureRow(index, f.el, !!f.inheritedFrom));
    if (rows.length) out.push({ title: 'items', rows });
  }
  return out;
}

export function elementNode(index: ModelIndex, el: IRElement, id = el.id, extra: Partial<DNode> = {}): DNode {
  const type = el.category === 'usage' ? index.typeLabel(el.id) : null;
  const redefs = index.outgoing(el.id, 'Redefinition').map((r) => r.targetRef?.text ?? '?');
  const generals = index.outgoing(el.id, 'Subclassification').map((r) => r.targetRef?.text ?? '?');
  const badges: DNode['badges'] = [];
  if (el.resolution !== 'resolved' && el.resolution !== 'n/a') badges.push({ text: el.resolution, tone: 'warn' });
  if (el.inErrorRegion) badges.push({ text: 'syntax error region', tone: 'warn' });
  let subtitle = '';
  if (type) subtitle += `: ${type}`;
  if (redefs.length) subtitle += `${subtitle ? ' ' : ''}:>> ${redefs.join(', ')}`;
  if (generals.length) subtitle += `${subtitle ? ' ' : ''}:> ${generals.join(', ')}`;
  if (el.multiplicity) subtitle += ` ${el.multiplicity.text}`;
  return {
    id,
    elementId: el.id,
    variant: el.category === 'definition' ? 'definition' : el.category === 'package' ? 'package' : 'usage',
    group: kindGroup(el.kind),
    stereotype: stereotype(el),
    title: el.name ?? index.label(el.id),
    subtitle: subtitle.trim() || undefined,
    badges,
    status: el.resolution,
    ...extra,
  };
}

export function truncate(text: string, max: number): string {
  const flat = text.replace(/\s+/g, ' ').trim();
  return flat.length > max ? `${flat.slice(0, max - 1)}…` : flat;
}
