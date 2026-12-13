import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api, type Session } from './api';
import type { Approval, Offer, Proposal } from './Buyer';
import BuyerBasket from './BuyerBasket';
import {
  basketBrief, bounded, editRow, newRow, runItem, supplierGroups, verifiedCertificate,
  type Action, type BasketRow,
} from './basketRequests';
import type { BuyerBatchEvent } from './Voice';

vi.mock('./api', () => ({ api: vi.fn() }));
const post = vi.mocked(api);
const session: Session = {
  uid: 'buyer', workspace_id: 'desk', workspace_name: 'Desk', email: '', roles: ['buyer'],
  supplier_ids: ['own'], voice: true, extraction: false,
};
const item = { product: 'Rice', quantity: '2.5', unit: 'kg', destination: 'Pune', deadline: '2099-04-05',
  currency: 'KWD', budget: '2.001', profile: 'food' };
const offer: Offer = {
  offer_id: 'offer', supplier_id: 'seller', supplier_name: 'Mill', product_name: 'Rice', profile_id: 'food',
  quantity: '3', unit: 'kg', price_minor: 450, currency: 'KWD', lead_days: 1, source_revision: 'v1',
  published_at: '2026-01-01T00:00:00Z', expires_at: null, observed_at: null, attributes: {}, evidence_ids: [],
};
const requirement = { ...basketBrief(newRow(item).fields), request_id: 'req', requirement_version: 1 };
const proposal: Proposal = {
  request_id: 'req', requirement_version: 1, run_id: 'run', offers: [offer],
  source_versions: { offer: 'v1' }, candidate_offer_ids: ['offer'], unresolved_fields: [], public_summary: 'One offer.',
};
const approval: Approval = { requirement, offer, approval_id: 'app', payload_hash: 'hash', expires_at: '2099-01-01T00:00:00Z' };
function selected(): BasketRow {
  return { ...newRow(item), result: { requirement, proposal }, selected: offer };
}
function reviewed(): BasketRow {
  return { ...selected(), review: { approval, key: 'fixed' } };
}
const run = (row: BasketRow, action: Action) => runItem(session, row, action, () => {}, () => true);

beforeEach(() => post.mockReset());

describe('Buyer basket', () => {
  it('renders editable partial voice rows without an implicit search or approval', () => {
    const batch: BuyerBatchEvent = { type: 'buyer_batch', summary: 'Two items', items: [
      { ...item, required_evidence: ['Quality', verifiedCertificate] }, { product: 'Paper' },
    ] };
    const html = renderToStaticMarkup(<BuyerBasket session={session} batch={batch} active={false} close={() => {}} />);
    expect(html).toContain('Item 1 · Rice');
    expect(html).toContain('Item 2 · Paper');
    expect(html).toContain('Compare all');
    expect(html).toContain('Issuer verification is unavailable');
    expect(html.match(/Require verified certification/g)).toHaveLength(2);
    expect(html).not.toContain('Approve 1');
    expect(post).not.toHaveBeenCalled();
    expect(basketBrief(newRow(batch.items[0]).fields)).toMatchObject({
      budget_minor: 2001, required_evidence: ['Quality', verifiedCertificate],
    });
  });

  it('blocks invalid rows independently and stops after unmount', async () => {
    const bad = await run(newRow({ product: 'Paper' }), 'compare');
    expect(bad.error).toMatch(/quantity/);
    expect(post).not.toHaveBeenCalled();
    let mounted = true;
    post.mockImplementationOnce(async () => { mounted = false; return requirement; });
    await runItem(session, newRow(item), 'compare', () => {}, () => mounted);
    expect(post).toHaveBeenCalledTimes(1);
  });

  it('bounds parallel work to three items and visits each once', async () => {
    let busy = 0, peak = 0;
    const calls: number[] = [];
    const ids = Array.from({ length: 12 }, (_, i) => i);
    await bounded(ids, async id => {
      calls.push(id);
      peak = Math.max(peak, ++busy);
      await Promise.resolve();
      busy--;
    });
    expect(peak).toBe(3);
    expect(calls).toEqual(ids);
  });

  it('compares through workspace requests and runs, then reviews only the selected snapshot', async () => {
    post.mockResolvedValueOnce(requirement).mockResolvedValueOnce({ run_id: 'run' })
      .mockResolvedValueOnce(proposal).mockResolvedValueOnce(approval);
    const result = await run(newRow(item), 'compare');
    expect(result.result).toEqual({ requirement, proposal });
    expect(result.selected).toBeUndefined();
    const review = await run({ ...result, selected: offer }, 'review');
    expect(review.review?.approval).toEqual(approval);
    expect(post.mock.calls.map(([s, path]) => [s.workspace_id, path])).toEqual([
      ['desk', '/requests'], ['desk', '/runs'], ['desk', '/runs/run/execute'], ['desk', '/approvals'],
    ]);
    expect(post.mock.calls.at(-1)?.[2]).toEqual({ run_id: 'run', offer_id: 'offer' });
    const edited = editRow(review, { quantity: '3' });
    expect(edited).toEqual({ id: result.id, fields: { ...result.fields, quantity: '3' } });
    expect(editRow(review, { currency: 'USD' }).fields.budget).toBe('');
  });

  it.each([
    { run_id: 'wrong' }, { requirement_version: 2 }, { source_versions: { offer: 'v2' } },
    { candidate_offer_ids: [] }, { offers: [{ ...offer, supplier_id: 'own' }] },
  ])('rejects a stale or unauthorized proposal %o', async patch => {
    post.mockResolvedValueOnce(requirement).mockResolvedValueOnce({ run_id: 'run' })
      .mockResolvedValueOnce({ ...proposal, ...patch });
    const result = await run(newRow(item), 'compare');
    expect(result.error).toBeTruthy();
    expect(result.result).toBeUndefined();
  });

  it('groups by scoped supplier identity, never by name, and omits saved rows', () => {
    const a = selected();
    const b = { ...selected(), selected: { ...offer, supplier_name: 'Mill Co.' } };
    const c = { ...selected(), selected: { ...offer, supplier_id: 'other' } };
    const d = { ...selected(), selected: { ...offer, offer_id: 'market_opaque' } };
    expect(supplierGroups([a, b, c, d, newRow()])).toEqual([[a, b], [c], [d]]);
  });

  it('rejects changed review terms and expired approvals before confirmation', async () => {
    post.mockResolvedValueOnce({ ...approval, offer: { ...offer, price_minor: 800 } });
    expect((await run(selected(), 'review')).result).toBeUndefined();
    const expired = { ...reviewed(), review: { approval: { ...approval, expires_at: '2001-01-01' }, key: 'a' } };
    const next = await run(expired, 'confirm');
    expect(next.review).toBeUndefined();
    expect(next.error).toContain('expired');
    expect(post).toHaveBeenCalledTimes(1);
  });

  it('retries only the uncertain confirmation using its original key, even after expiry', async () => {
    const draft = { requirement, offer, draft_id: 'done', stale: false };
    post.mockResolvedValueOnce(draft).mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(draft);
    const first = await run(reviewed(), 'confirm');
    const failed = await run({ ...reviewed(), review: { approval: { ...approval, approval_id: 'app2' }, key: 'retry' } }, 'confirm');
    expect(first.draft?.draft_id).toBe('done');
    expect(failed.uncertain).toBe(true);
    expect(supplierGroups([first, failed])).toEqual([[failed]]);
    expect(editRow(failed, { product: 'Changed' })).toBe(failed);
    await run(first, 'confirm');
    failed.review!.approval.expires_at = '2001-01-01';
    expect((await run(failed, 'confirm')).draft).toEqual(draft);
    expect(post).toHaveBeenCalledTimes(3);
    expect(post.mock.calls[1]).toEqual(post.mock.calls[2]);
    expect(post.mock.calls[1]).toEqual([session, '/approvals/app2/confirm',
      { approved: true, idempotency_key: 'retry', payload_hash: 'hash' }]);
  });

  it('clears the entire affected result on a conflict, and only the approval on timeout', async () => {
    post.mockRejectedValueOnce({ status: 409 }).mockRejectedValueOnce({ status: 410 });
    const conflict = await run(reviewed(), 'confirm');
    expect(conflict.result).toBeUndefined();
    expect(conflict.review).toBeUndefined();
    expect(conflict.selected).toBeUndefined();
    const expired = await run(reviewed(), 'confirm');
    expect(expired.review).toBeUndefined();
    expect(expired.selected).toEqual(offer);
  });
});
