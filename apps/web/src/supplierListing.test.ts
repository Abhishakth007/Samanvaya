import { describe, expect, it } from 'vitest';
import { productInput, startEdit } from './supplierCatalogue';
import { applyListing, listingGaps, manualChanges } from './supplierListing';
import type { SupplierDraftEvent } from './Voice';

const fields = {
  product_name: 'Basmati Rice', supplier_name: 'River Mill', price: '120.55', currency: 'INR',
  quantity: '100.5', unit: 'kg', lead_days: '0', profile_id: 'food', expires_on: '2030-11-01',
};
function snapshot(data: SupplierDraftEvent['fields']): SupplierDraftEvent {
  return { type: 'supplier_draft', fields: data, summary: 'Review details', missing: [] };
}

describe('New supplier listing', () => {
  it('does not assume a supplier, currency or unit when receiving partial speech', () => {
    const next = applyListing(startEdit('Earlier supplier'), {}, snapshot({ product_name: 'Basmati Rice' }));
    expect(next).toMatchObject({ product_name: 'Basmati Rice', profile_id: 'general', supplier_name: '', currency: '', unit: '' });
    expect(listingGaps(next)).toEqual(['supplier_name', 'quantity', 'unit', 'price', 'currency', 'lead_days']);
  });

  it('uses the reviewed decimal price and local end of day on the existing form', () => {
    const next = applyListing(startEdit(''), {}, snapshot(fields));
    expect(listingGaps(next)).toEqual([]);
    expect(next.expires_at).toBe('2030-11-01T23:59:59');
    expect(productInput(next, 'assigned')).toMatchObject({
      supplier_id: 'assigned', price_minor: 12055, lead_days: 0, profile_id: 'food', quantity: '100.5',
      expires_at: new Date('2030-11-01T23:59:59').toISOString(),
    });
  });

  it('keeps manual changes and explicit clears while applying later corrections', () => {
    const initial = applyListing(startEdit(''), {}, snapshot(fields));
    const edits = { price: '100', supplier_name: '', expires_at: '2031-02-01T15:22:00' };
    const listing = manualChanges({ manual: {} }, edits);
    const next = applyListing({ ...initial, ...edits }, listing.manual,
      snapshot({ ...fields, price: '15', quantity: '110', lead_days: '5' }));
    expect(next).toMatchObject({ ...edits, quantity: '110', lead_days: '5' });
    expect(listingGaps(next)).toEqual(['supplier_name']);
  });

  it('clears retracted values and keeps identity, evidence, observations and custom fields local', () => {
    const initial = applyListing(startEdit(''), {}, snapshot(fields));
    const local = { observed_at: '2026-01-01T00:00:00', rows: [{ key: 'grade', value: 'A' }], evidence_ids: ['abc'] };
    const untrusted = { ...fields, price: undefined, expires_on: undefined, profile_id: '__proto__',
      publishKey: 'other', evidence_ids: ['invalid'], supplier_id: 'unassigned', rows: [] };
    const next = applyListing({ ...initial, ...local }, {}, snapshot(untrusted));
    expect(next).toMatchObject({ ...local, price: '', expires_at: '', profile_id: 'general', publishKey: initial.publishKey });
    expect(next).not.toHaveProperty('supplier_id');
    expect(listingGaps(next)).toEqual(['price']);
  });
});
