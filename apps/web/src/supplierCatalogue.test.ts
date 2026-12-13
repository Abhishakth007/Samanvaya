import { describe, expect, it } from 'vitest';
import { deliveryDetails, evidenceChanged, parseCsv, productInput, retryIdentity, stamp, startEdit, submitWrite } from './supplierCatalogue';

const session = { workspace_id: 'local', uid: 'member' };
const header = 'product_name,quantity,price,supplier_name,unit,attribute.specification';

describe('Supplier delivery attributes', () => {
  const value = { ...startEdit('Mill'), product_name: 'Boxes', price: '25', quantity: '50' };
  const shipping = { origin_city: 'Pune', origin_country: 'India', origin_state: 'Maharashtra',
    interstate: 'yes', interstate_days: '1', international: 'yes', international_days: '6', export_countries: 'all' };
  const offer = {
    ...productInput({ ...value, ...shipping, rows: [{ key: 'grade', value: 'A' }] }, 'mill'),
    offer_id: 'offer', published_at: '2026-01-01T00:00:00Z', source_revision: 'r1', evidence_revisions: {},
  };

  it('separates dedicated controls from custom fields and round-trips stock edits', () => {
    const edit = startEdit('', offer);
    expect(edit.rows).toEqual([{ key: 'grade', value: 'A' }]);
    expect(edit).toMatchObject(shipping);
    expect(productInput({ ...edit, quantity: '0' }, 'mill', offer).attributes).toEqual(offer.attributes);
    expect(deliveryDetails(offer)).toEqual({
      'Ships from': 'Pune, Maharashtra, India', 'Local lead time': 'Unknown',
      Interstate: 'Yes · 1 day', International: 'Yes · 6 days', Destinations: 'All countries',
    });
  });

  it('omits inactive fields and never infers routes from existing local timing', () => {
    const edit = { ...startEdit('', offer), interstate: '', international: 'no', lead_days: '0' };
    const product = productInput(edit, 'mill', offer);
    expect(product.attributes).toEqual({ origin_city: 'Pune', origin_country: 'India', origin_state: 'Maharashtra',
      grade: 'A', international: 'no' });
    expect(deliveryDetails(product)).toMatchObject({ 'Local lead time': '0 days', Interstate: 'Unknown', International: 'No' });
    expect(deliveryDetails(product)).not.toHaveProperty('Destinations');
  });

  it('shows incomplete timing as unknown and requires correction before republishing', () => {
    const partial = { ...offer, attributes: { international: 'yes' } };
    expect(deliveryDetails(partial)).toMatchObject({ International: 'Yes · Timing unknown', Destinations: 'Unknown' });
    expect(() => productInput(startEdit('', partial), 'mill', partial)).toThrow(/international delivery time/);
  });

  it.each([{ interstate: 'maybe' }, { interstate_days: '-1' }, { international_days: '2.5' },
    { export_countries: '' }, { export_countries: 'all, Nepal' }, { export_countries: 'Nepal, , Bhutan' }])(
    'rejects invalid shipping values %o', patch => {
      expect(() => productInput({ ...value, ...shipping, ...patch }, 'mill')).toThrow(/countries|delivery/);
    });

  it('guards against overwrites and enforces the shared attribute limit', () => {
    expect(() => productInput({ ...value, rows: [{ key: ' origin_city ', value: 'Other' }] }, 'mill')).toThrow(/delivery section/);
    const rows = Array.from({ length: 57 }, (_, i) => ({ key: 'info' + i, value: 'test' }));
    expect(() => productInput({ ...value, ...shipping, rows }, 'mill')).toThrow(/64 fields/);
  });

  it('recognizes delivery fields from existing attribute.* CSV columns', () => {
    const [row] = parseCsv(header + ',attribute.international,attribute.international_days,attribute.export_countries\n' +
      'Box,1,2,Mill,box,Small,yes,12,"Nepal,Bhutan"', 'mill', '');
    expect(row.issue).toBe('');
    expect(row.edit.rows).toEqual([{ key: 'specification', value: 'Small' }]);
    expect(productInput(row.edit, 'mill').attributes).toEqual({
      specification: 'Small', international: 'yes', international_days: '12', export_countries: 'Nepal, Bhutan',
    });
  });
});

describe('Supplier CSV review', () => {
  it('keeps quoted multiline attributes through editing and submission', () => {
    const [row] = parseCsv(header + '\r\nBolt,1,2,Example,box,"line one\r\nline two"', 'demo', '');
    expect(row.issue).toBe('');
    expect(row.edit.rows[0].value).toBe('line one\nline two');
    expect(productInput(row.edit, 'demo').attributes.specification).toBe(row.edit.rows[0].value);
  });

  it('counts Unicode code points and flags names and units beyond server limits', () => {
    const name = '📦'.repeat(200);
    const rows = parseCsv([header, [name, 1, 2, name, 'X'.repeat(40), ''].join(','),
      [name + 'Z', 1, 2, 'Example', 'box', ''].join(','),
      ['Bolt', 1, 2, name + 'X', 'box', ''].join(','),
      ['Bolt', 1, 2, 'Example', 'X'.repeat(41), ''].join(',')].join('\n'), 'demo', '');
    expect(rows.map(row => row.issue)).toEqual(['', expect.stringContaining('200'),
      expect.stringContaining('200'), expect.stringContaining('40')]);
  });

  it('rejects a malformed replacement and marks reserved keys for correction', () => {
    expect(() => parseCsv('bad,headers\nTea,2', 'demo', 'Example')).toThrow(/headers/);
    const [row] = parseCsv('product_name,quantity,price,attribute.__name__\nBox,1,2,value', 'demo', 'Example');
    expect(row.issue).toMatch(/double underscores/);
  });

  it('shows different seconds within the same minute', () => {
    expect(stamp('2030-01-05T10:22:01Z')).not.toBe(stamp('2030-01-05T10:22:59Z'));
  });
});

describe('Supplier retry identities', () => {
  it('binds a publication to one row while giving changed drafts distinct keys', async () => {
    const [first, second] = parseCsv('product_name,quantity,price\nBox,1,2\nBox,1,2', 'demo', 'Example');
    expect(first.edit.publishKey).not.toBe(second.edit.publishKey);
    const body = productInput(first.edit, 'demo');
    const retry = await retryIdentity(session, 'offer', [body, first.row], first.edit.publishKey);
    const changed = await retryIdentity(session, 'offer', [{ ...body, quantity: '2' }, first.row], first.edit.publishKey);
    expect(changed.key).toBe(retry.key);
    expect(changed.draftKey).not.toBe(retry.draftKey);
    await expect(submitWrite(retry, async () => { throw Error('Lost response'); })).rejects.toThrow(/Retry/);
    const reopened = await retryIdentity(session, 'offer', [body, first.row]);
    expect(reopened.key).toBe(retry.key);
    expect(reopened.draftKey).toBe(retry.draftKey);
    expect((await retryIdentity(session, 'offer', [body, second.row])).key).not.toBe(retry.key);
    await submitWrite(reopened, async () => 'confirmed');
    expect((await retryIdentity(session, 'offer', [body, first.row])).key).not.toBe(retry.key);
  });

  it('scopes pending uploads to the same principal, workspace, supplier and content', async () => {
    const data = ['demo', 'proof.png', 'checksum'];
    const first = await retryIdentity(session, 'upload', data);
    await expect(submitWrite(first, async () => {
      throw Object.assign(Error('Unavailable'), { status: 503 });
    })).rejects.toThrow(/Retry/);
    expect((await retryIdentity(session, 'upload', data)).key).toBe(first.key);
    for (const other of [{ ...session, uid: 'other' }, { ...session, workspace_id: 'other' }])
      expect((await retryIdentity(other, 'upload', data)).key).not.toBe(first.key);
    expect((await retryIdentity(session, 'upload', ['second', ...data.slice(1)])).key).not.toBe(first.key);
    expect((await retryIdentity(session, 'upload', [...data, 'changed'])).key).not.toBe(first.key);
    await submitWrite(first, async () => 'confirmed');
    expect((await retryIdentity(session, 'upload', data)).key).not.toBe(first.key);
  });

  it('allows a new review after a definitive conflict', async () => {
    const retry = await retryIdentity(session, 'offer', ['box']);
    await expect(submitWrite(retry, async () => {
      throw Object.assign(Error('Changed'), { status: 409 });
    })).rejects.toThrow('Changed');
    expect((await retryIdentity(session, 'offer', ['box'])).key).not.toBe(retry.key);
  });
});

it('compares pinned revisions to the latest published document and clears a resolved warning', () => {
  const snapshot = { evidence_ids: ['file'], evidence_revisions: { file: 'old' } };
  const file = { file_id: 'file', name: 'paper.pdf', supplier_id: 'demo', scope: 'product',
    reference: 'Box', fields: {}, status: 'published' as const, source_revision: 'new' };
  const current = new Map([['file', file]]);
  expect(evidenceChanged(snapshot, new Map())).toBe(true);
  expect(evidenceChanged(snapshot, current)).toBe(true);
  const revised = { ...snapshot, evidence_revisions: { file: 'new' } };
  expect(evidenceChanged(revised, current)).toBe(false);
  expect(evidenceChanged(revised, new Map([['file', { ...file, status: 'uploaded' }]]))).toBe(true);
});
