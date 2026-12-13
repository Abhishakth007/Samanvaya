import { describe, expect, it } from 'vitest';
import { productInput, startEdit } from './supplierCatalogue';
import { applyListing, deliveryQuestion, listingGaps, manualChanges } from './supplierListing';
import type { SupplierDraftEvent } from './Voice';

const fields = {
  product_name: 'Basmati Rice', supplier_name: 'River Mill', price: '120.55', currency: 'INR',
  quantity: '100.5', unit: 'kg', lead_days: '0', profile_id: 'food', expires_on: '2030-11-01',
};
function snapshot(data: SupplierDraftEvent['fields']): SupplierDraftEvent {
  return { type: 'supplier_draft', fields: data, summary: 'Review details', missing: [] };
}

describe('New supplier listing', () => {
  const delivery = {
    origin_city: 'Surat', origin_state: 'Gujarat', origin_country: 'India',
    interstate: 'yes', interstate_days: '0', international: 'yes', international_days: '9',
    export_countries: 'Nepal, Bhutan',
  };

  it('maps a voice snapshot to flat offer attributes while retaining the local lead time', () => {
    const next = applyListing(startEdit(''), {}, snapshot({ ...fields, ...delivery, lead_days: '1' }));
    const input = productInput(next, 'assigned');
    expect(input.attributes).toEqual(delivery);
    expect(input.lead_days).toBe(1);
    expect(input).not.toHaveProperty('origin_city');
    expect(deliveryQuestion(next)).toBe('');
  });

  it('keeps entered timings, route selection and explicit clears during voice corrections', () => {
    const initial = applyListing(startEdit(''), {}, snapshot({ ...fields, ...delivery }));
    const patch = { interstate_days: '2', international: 'no', origin_city: '' };
    const { manual } = manualChanges({ manual: {} }, patch);
    const next = applyListing({ ...initial, ...patch }, manual,
      snapshot({ ...fields, ...delivery, interstate: 'no', origin_state: 'Goa' }));
    expect(next).toMatchObject({ ...patch, interstate: 'yes', origin_state: 'Goa' });
    expect(productInput(next, 'assigned').attributes).toEqual({
      origin_state: 'Goa', origin_country: 'India', interstate: 'yes', interstate_days: '2', international: 'no',
    });
  });

  it('restores the reviewed baseline when an edit snapshot retracts a suggestion', () => {
    const base = { ...startEdit('Mill'), ...delivery, price: '12', quantity: '5', product_name: 'Bolts' };
    const changed = applyListing(base, {}, snapshot({ ...fields, ...delivery, origin_city: 'Vadodara' }), base);
    expect(changed.origin_city).toBe('Vadodara');
    expect(applyListing(changed, {}, snapshot({ quantity: '7' }), base)).toEqual({ ...base, quantity: '7' });
  });

  it('asks about origin and only follows up on enabled routes', () => {
    const value = startEdit('');
    expect(deliveryQuestion(value)).toMatch(/city/);
    const full = { ...value, ...delivery };
    expect(deliveryQuestion({ ...full, interstate: '' })).toMatch(/other states/);
    expect(deliveryQuestion({ ...full, interstate_days: '' })).toMatch(/days.*interstate/);
    expect(deliveryQuestion({ ...full, interstate: 'no', interstate_days: '', international: '' })).toMatch(/other countries/);
    expect(deliveryQuestion({ ...full, export_countries: '' })).toMatch(/Which countries/);
    expect(deliveryQuestion({ ...full, international_days: '' })).toMatch(/days.*international/);
    expect(deliveryQuestion({ ...full, international: 'no', export_countries: '', international_days: '' })).toBe('');
  });

  it('removes old delivery estimates when a supplier declines a route by voice', () => {
    const base = { ...startEdit('Mill'), ...delivery };
    const next = applyListing(base, {}, snapshot({ ...fields, international: 'no' }), base);
    expect(next).toMatchObject({ international: 'no', international_days: '', export_countries: '', interstate_days: '0' });
    expect(productInput(next, 'assigned').attributes).not.toHaveProperty('export_countries');
    const reopened = applyListing(next, {}, {
      ...snapshot({ ...fields, international: 'yes' }), missing: ['international_days', 'export_countries'],
    }, base);
    expect(reopened).toMatchObject({ international: 'yes', international_days: '', export_countries: '' });
  });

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
