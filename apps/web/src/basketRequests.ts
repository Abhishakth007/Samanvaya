import { api, type Session } from './api';
import type { Approval, Draft, Offer, Proposal } from './Buyer';
import { evidenceProblem, type Brief, type Requirement } from './buyerRequest';
import { matchesRequest } from './deskSearch';
import { minorUnits } from './money';
import type { BuyerBatchEvent } from './Voice';
import type { BasketField } from './voiceSession';

export const verifiedCertificate = 'Issuer-verified certificate';
export const verificationNotice = 'No offers qualify yet. Issuer verification is unavailable. Supplier claims and format checks cannot establish authenticity.';

export function requestEvidence(text: string, verifiedOnly: boolean) {
  const labels = new Set(text.split(',').map(item => item.trim()).filter(Boolean));
  if (verifiedOnly) labels.add(verifiedCertificate);
  return [...labels];
}

export type Fields = Record<BasketField, string> & { evidence: string; verifiedOnly: boolean };
export type BasketRow = {
  id: string;
  fields: Fields;
  result?: { requirement: Requirement; proposal: Proposal };
  selected?: Offer;
  review?: { approval: Approval; key: string };
  uncertain?: boolean;
  draft?: Draft;
  error?: string;
  progress?: string;
};

export function newRow(item: BuyerBatchEvent['items'][number] = {}): BasketRow {
  const evidence = item.required_evidence ?? [];
  return {
    id: crypto.randomUUID(),
    fields: {
      product: item.product ?? '', quantity: item.quantity ?? '', unit: item.unit ?? '',
      destination: item.destination ?? '', deadline: item.deadline ?? '',
      profile: item.profile?.toLowerCase() ?? 'general', budget: item.budget ?? '',
      currency: item.currency?.toUpperCase() ?? (item.budget ? '' : 'INR'),
      evidence: evidence.filter(value => value !== verifiedCertificate).join(', '),
      verifiedOnly: evidence.includes(verifiedCertificate),
    },
  };
}

export function editRow(row: BasketRow, changes: Partial<Fields>): BasketRow {
  if (row.draft || row.uncertain) return row;
  const fields = { ...row.fields, ...changes };
  if (fields.currency !== row.fields.currency && row.fields.currency && row.fields.budget) {
    fields.budget = '';
    return { id: row.id, fields, error: 'Currency changed. Re-enter your budget if needed.' };
  }
  return { id: row.id, fields };
}

export function basketBrief(fields: Fields): Brief {
  const product_query = fields.product.trim(), quantity = fields.quantity.trim(), unit = fields.unit.trim();
  const destination = fields.destination.trim(), currency = fields.currency.trim().toUpperCase();
  const { deadline, profile: profile_id } = fields;
  if (!product_query || !unit || !destination || !deadline || !quantity)
    throw Error('Enter the product, quantity, unit, destination and deadline.');
  if (product_query.length > 500 || unit.length > 40 || destination.length > 300)
    throw Error('Use up to 500 characters for the product, 40 for the unit and 300 for the destination.');
  if (!/^\d+(\.\d+)?$/.test(quantity) || !/[1-9]/.test(quantity) || quantity.length > 32)
    throw Error('Enter a positive quantity using up to 32 characters.');
  if (!/^\d{4}-\d{2}-\d{2}$/.test(deadline) || deadline < new Date().toISOString().slice(0, 10))
    throw Error('Choose today or a later deadline in UTC.');
  if (!['general', 'food', 'textiles'].includes(profile_id)) throw Error('Choose a product profile.');
  if (!/^[A-Z]{3}$/.test(currency)) throw Error('Enter a three-letter currency code.');
  const budget_minor = fields.budget.trim() ? minorUnits(fields.budget.trim(), currency) : null;
  if (budget_minor === 0) throw Error('Enter a positive budget or leave it blank.');
  const required_evidence = requestEvidence(fields.evidence, fields.verifiedOnly);
  const issue = evidenceProblem(required_evidence);
  if (issue) throw Error(issue);
  return { product_query, quantity, unit, destination, deadline, currency, profile_id,
    profile_version: 1, budget_minor, required_evidence };
}

export function supplierGroups(rows: BasketRow[]) {
  const groups = new Map<string, BasketRow[]>();
  for (const row of rows) {
    const offer = row.selected;
    if (!offer || row.draft) continue;
    const key = JSON.stringify([!!offer.marketplace || offer.offer_id.startsWith('market_'), offer.supplier_id]);
    const group = groups.get(key) ?? [];
    group.push(row);
    groups.set(key, group);
  }
  return [...groups.values()];
}

export async function bounded<T>(items: T[], task: (item: T) => Promise<void>) {
  let next = 0;
  async function worker() {
    while (next < items.length) await task(items[next++]);
  }
  await Promise.all(Array.from({ length: Math.min(3, items.length) }, worker));
}

function sameRecord(left: unknown, right: unknown): boolean {
  if (left === right) return true;
  if (!left || !right || typeof left !== 'object' || typeof right !== 'object') return false;
  return Object.keys(left).length === Object.keys(right).length &&
    Object.entries(left).every(([k, v]) => Object.hasOwn(right, k) && sameRecord(v, Reflect.get(right, k)));
}

function currentCandidate(session: Session, proposal: Proposal, offer: Offer) {
  return !!offer.supplier_id && !session.supplier_ids.includes(offer.supplier_id) &&
    !!offer.source_revision && proposal.candidate_offer_ids.includes(offer.offer_id) &&
    proposal.source_versions[offer.offer_id] === offer.source_revision;
}

export type Action = 'compare' | 'review' | 'confirm';
const outdated = 'The request or supplier record changed. Compare this item again.';

// Each item has its own request, review, and replay key. A failed sibling never
// changes the identity of a confirmation whose response may have been lost.
export async function runItem(session: Session, row: BasketRow, action: Action,
  progress: (message: string) => void, active: () => boolean): Promise<BasketRow> {
  if (row.draft || (row.uncertain && action !== 'confirm')) return row;
  const base = { id: row.id, fields: row.fields };
  const clean = { ...row, error: undefined, progress: undefined };
  let confirming = false;
  try {
    if (!active()) return row;
    if (action === 'compare') {
      const brief = basketBrief(row.fields);
      progress('Saving request…');
      const requirement = await api<Requirement>(session, '/requests', brief);
      if (!active()) return row;
      const { request_id, requirement_version, ...saved } = requirement;
      if (!request_id || !requirement_version || !sameRecord(brief, saved)) return { ...base, error: outdated };
      progress('Planning search…');
      const { run_id } = await api<{ run_id: string }>(session, '/runs', {
        request_id, requirement_version, idempotency_key: crypto.randomUUID(),
      });
      if (!active()) return row;
      progress('Checking offers…');
      const proposal = await api<Proposal>(session, '/runs/' + encodeURIComponent(run_id) + '/execute', {});
      if (!matchesRequest(requirement, run_id, proposal) ||
          proposal.offers.some(o => !currentCandidate(session, proposal, o))) return { ...base, error: outdated };
      if (proposal.offers.length && brief.required_evidence.includes(verifiedCertificate))
        return { ...base, error: verificationNotice };
      return { ...base, result: { requirement, proposal } };
    }
    const { selected, result, review } = row;
    if (!selected || !result || !currentCandidate(session, result.proposal, selected) ||
        !result.proposal.offers.some(o => sameRecord(o, selected))) return { ...base, error: outdated };
    const matches = (snapshot: Approval | Draft) =>
      sameRecord(snapshot.requirement, result.requirement) && sameRecord(snapshot.offer, selected);
    if (action === 'review') {
      progress('Rechecking offer…');
      const approval = await api<Approval>(session, '/approvals', {
        run_id: result.proposal.run_id, offer_id: selected.offer_id,
      });
      if (!matches(approval) || !approval.approval_id || !approval.payload_hash)
        return { ...base, error: outdated };
      return { ...clean, review: { approval, key: crypto.randomUUID() } };
    }
    if (!review || !matches(review.approval)) return { ...base, error: outdated };
    const { approval, key } = review;
    if (!row.uncertain && !(Date.parse(approval.expires_at) > Date.now()))
      return { ...clean, review: undefined, error: 'Review expired. Review this selection again.' };
    progress('Saving unsent draft…');
    confirming = true;
    const draft = await api<Draft>(session, '/approvals/' + encodeURIComponent(approval.approval_id) + '/confirm', {
      payload_hash: approval.payload_hash, approved: true, idempotency_key: key,
    });
    if (!draft.draft_id || !matches(draft)) throw Error('Unexpected draft response.');
    return { ...base, draft };
  } catch (error) {
    const status = (error as {status?: number})?.status;
    if (status === 409) return { ...base, error: outdated };
    if (status === 410) return { ...clean, review: undefined, uncertain: false, error: 'Review expired. Review again.' };
    if (confirming) return { ...clean, uncertain: true,
      error: 'Save unconfirmed. Check saved drafts or retry with the same approval.' };
    const message = status === 429 ? 'Request limit reached. Retry later.' :
      error instanceof Error ? error.message : 'Connection interrupted. Retry this item.';
    return { ...(action === 'compare' ? base : clean), review: undefined, error: message };
  }
}
