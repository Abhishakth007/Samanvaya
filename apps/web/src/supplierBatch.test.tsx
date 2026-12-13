import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import SupplierBatch from './SupplierBatch';
import { appendRows, batchKey, clearSignedOutBatches, publishSelected, restoreBatch, reviewRow,
  saveBatch, selectable, voiceRows, type BatchRow } from './supplierBatchRows';
import { parseCsv, productInput, startEdit, type Draft, type Offer } from './supplierCatalogue';
import type { SupplierBatchEvent } from './Voice';

const supplier = 'mill';
const session = { uid: 'member', workspace_id: 'workspace' };
const fields = { product_name: 'Box', supplier_name: 'Mill', price: '3', currency: 'INR', quantity: '5', unit: 'piece',
  origin_city: 'Delhi', interstate: 'yes', interstate_days: '3', certified: 'yes', certifications: 'ISO 9001', upload_ready: 'no' };
const edit = { ...startEdit(''), ...fields };
const event: SupplierBatchEvent = { type: 'supplier_batch', summary: 'One ready', rows: [
  { fields, missing: [], summary: 'Review' },
  { fields: { ...fields, product_name: 'Bag', price: undefined }, missing: ['price', 'origin_state'], invalid: ['price'], summary: 'Check price' },
] };
const good = { ...reviewRow(edit, supplier), selected: true };
const draft: Draft = { ...productInput(edit, supplier), draft_id: 'draft', offer_id: 'offer', evidence_revisions: {} };
const offer: Offer = { ...draft, source_revision: 'revision', published_at: '2026-01-01T00:00:00Z' };
function actions() {
  return { draft: vi.fn().mockResolvedValue(draft), publish: vi.fn().mockResolvedValue(offer),
    update: vi.fn(), active: () => true, progress: vi.fn() };
}
function storage() {
  const map = new Map<string, string>();
  vi.stubGlobal('sessionStorage', { getItem: (key: string) => map.get(key), setItem: (k: string, v: string) => map.set(k, v),
    removeItem: (key: string) => map.delete(key), get length() { return map.size; }, key: (i: number) => [...map.keys()][i] });
  return map;
}
afterEach(() => vi.unstubAllGlobals());

describe('Supplier batch input and private drafts', () => {
  it('keeps corrections, certificate and route data with their own product, blocking incomplete rows', () => {
    const rows = voiceRows(event, supplier);
    expect(rows[0].edit).toMatchObject(fields);
    expect(rows.map(selectable)).toEqual([true, false]);
    const second = rows[1];
    expect(second.edit.publishKey).not.toBe(rows[0].edit.publishKey);
    expect(reviewRow({ ...second.edit, price: '2' }, supplier, second.required).issue).toMatch(/State/);
    expect(reviewRow({ ...second.edit, price: '2', origin_state: 'Delhi' }, supplier, second.required).issue).toBe('');
    const local = { value: { ...edit, price: '6', evidence_ids: ['private-file'] }, listing: { manual: { price: true as const } } };
    const reversed = voiceRows({ ...event, rows: [...event.rows].reverse() }, supplier, local);
    expect(reversed[0].edit.evidence_ids).toEqual([]);
    expect(reversed[1].edit).toMatchObject({ price: '6', evidence_ids: ['private-file'] });
    expect(() => voiceRows({ ...event, rows: [event.rows[0]] }, supplier)).toThrow(/2 to 12/);
  });

  it('appends CSV without duplicating identical products or dropping problem rows', () => {
    const csv = 'product_name,quantity,price,attribute.certified,attribute.certifications,attribute.upload_ready,attribute.interstate,attribute.interstate_days\n' +
      'Carton,3,2,yes,ISO 9001,no,yes,3\nCarton,3,2,yes,ISO 9001,no,yes,3\nBag,,3,no,,,no,';
    const rows = appendRows([], parseCsv(csv, supplier, 'Mill'), supplier);
    expect(rows).toHaveLength(2);
    expect(rows[0].edit).toMatchObject({ certified: 'yes', certifications: 'ISO 9001', interstate_days: '3' });
    expect(rows[1].issue).toMatch(/stock/);
    expect(appendRows([{ ...rows[0], published: true }], [rows[0]], supplier)).toHaveLength(1);
    expect(appendRows([], [good], supplier, [offer])).toEqual([]);
  });

  it('restores only unfinished drafts without prior selections and clears them on sign-out', () => {
    const store = storage();
    const key = batchKey(session, supplier);
    const problem = { ...good, issue: 'Check row', pending: { offer_id: 'existing', draft_id: 'existing-draft' } };
    saveBatch(key, [problem, { ...good, published: true }]);
    expect(restoreBatch(key)).toEqual([{ ...problem, selected: false }]);
    for (const other of [batchKey(session, 'other'), batchKey({ ...session, uid: 'other' }, supplier),
      batchKey({ ...session, workspace_id: 'other' }, supplier)]) expect(restoreBatch(other)).toEqual([]);
    store.set('workspace', 'workspace');
    clearSignedOutBatches();
    expect(store.has(key)).toBe(true);
    store.delete('workspace');
    store.set('other', 'x');
    clearSignedOutBatches();
    expect([...store.keys()]).toEqual(['other']);
  });

  it('renders multi-entry fields, voice and CSV access, per-row status and explicit selection', () => {
    const props = { supplierId: supplier, files: [], name: 'Mill', saved: true, voice: true, summary: '',
      edit: vi.fn(), change: vi.fn(), load: vi.fn(), publish: vi.fn(), add: vi.fn(), close: vi.fn() };
    const empty = renderToStaticMarkup(<SupplierBatch {...props} rows={[]} />);
    expect(empty).toMatch(/Voice, text or full form.*Import CSV.*Product 1.*Product 2.*Review rows/);
    const html = renderToStaticMarkup(<SupplierBatch {...props} rows={[good, voiceRows(event, supplier)[1]]} />);
    expect(html).toContain('1 selectable · 1 needs attention');
    expect(html).toContain('Certification unverified · ISO 9001');
    expect(html).toContain('Publish selected (1)');
    expect(html).toContain('disabled=""');
  });
});

describe('Selected publication', () => {
  it('uses the catalogue draft and publish contract for selected eligible rows only', async () => {
    const api = actions();
    await publishSelected([good, { ...good, selected: false }, { ...good, issue: 'Missing' },
      { ...good, published: true }], supplier, [], api);
    expect(api.draft).toHaveBeenCalledExactlyOnceWith({ ...productInput(edit, supplier), idempotency_key: expect.any(String) });
    expect(api.publish).toHaveBeenCalledExactlyOnceWith('offer', { expected_revision: null, draft_id: 'draft', idempotency_key: edit.publishKey });
    expect(api.update.mock.calls.at(-1)?.[0][0].published).toBe(true);
    expect(api.progress.mock.calls.map(call => call[0])).toEqual(['Checking draft 1 of 1 · Box', 'Publishing 1 of 1 · Box']);
  });

  it('retries the original publication without another draft after a lost reply and reload', async () => {
    storage();
    const key = batchKey(session, supplier);
    const api = actions();
    api.update.mockImplementation(rows => saveBatch(key, rows));
    api.publish.mockRejectedValueOnce(Error('Lost response'));
    await publishSelected([good], supplier, [], api);
    const [retry] = restoreBatch(key);
    expect(retry.issue).toMatch(/unconfirmed/);
    expect(retry.pending).toEqual({ draft_id: 'draft', offer_id: 'offer' });
    await publishSelected([{ ...retry, selected: true }], supplier, [], api);
    expect(api.draft).toHaveBeenCalledTimes(1);
    expect(api.publish.mock.calls[0]).toEqual(api.publish.mock.calls[1]);
    expect(restoreBatch(key)).toEqual([]);
  });

  it('keeps failed rows private and continues with the next eligible product', async () => {
    const api = actions();
    api.draft.mockRejectedValueOnce(Object.assign(Error('Check the product'), { status: 422 }));
    await publishSelected([{ ...good, edit: { ...edit, product_name: 'Bag', publishKey: 'second' } }, good], supplier, [], api);
    const rows = api.update.mock.calls.at(-1)?.[0] as BatchRow[];
    expect(rows[0]).toMatchObject({ issue: 'Check the product', selected: false });
    expect(rows[1].published).toBe(true);
    expect(api.publish).toHaveBeenCalledTimes(1);
  });

  it.each([{ supplier_id: 'other' }, { invalid_evidence_ids: ['bad'] }, { evidence_ids: ['unknown'] }])(
    'prevents publication when draft ownership or evidence changes %o', async patch => {
      const api = actions();
      api.draft.mockResolvedValue({ ...draft, ...patch });
      await publishSelected([good], supplier, [], api);
      expect(api.publish).not.toHaveBeenCalled();
      expect(api.update.mock.calls[0][0][0].issue).toBeTruthy();
    });
});
