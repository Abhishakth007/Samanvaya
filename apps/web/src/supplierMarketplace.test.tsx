import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { MarketplaceReview } from './Supplier';
import { changeMarketplace, marketplaceDetails, productInput, startEdit, type Offer } from './supplierCatalogue';

const offer: Offer = {
  offer_id: 'local-rice', supplier_id: 'mill', supplier_name: 'River Mill', product_name: 'Basmati Rice',
  profile_id: 'food', quantity: '100.5', unit: 'kg', price_minor: 12550, currency: 'INR', lead_days: 1,
  observed_at: null, published_at: '2026-12-01T00:00:00Z', expires_at: null, source_revision: 'private-r1',
  attributes: { email: 'private@example.test', grade: 'private-spec' },
  evidence_ids: ['private-file'], evidence_revisions: { 'private-file': 'private-file-rev' },
};
const listed = { ...offer, marketplace: true, source_revision: 'public-r2' };

function dialog(product: Offer, busy = '', error = '') {
  return renderToStaticMarkup(<MarketplaceReview offer={product} workspace="River workspace"
    busy={busy} error={error} confirm={vi.fn()} close={vi.fn()} />);
}

describe('Supplier marketplace visibility', () => {
  it('keeps listing decisions out of new drafts, edits and stock updates', () => {
    const input = productInput(startEdit('', listed), 'mill', listed);
    expect(input).not.toHaveProperty('marketplace');
    expect(input).not.toHaveProperty('listed');
    expect(input).not.toHaveProperty('source_revision');
    expect(input.attributes).toEqual(offer.attributes);
  });

  it('previews only public facts and explains audience, persistence and withdrawal', () => {
    expect(marketplaceDetails(offer)).toEqual({
      Supplier: 'River Mill', Product: 'Basmati Rice', Profile: 'Food v1', Stock: '100.5 kg',
      'Unit price': 'INR 125.50 per kg', 'Lead time': '1 day',
      Observed: 'Unknown', Published: expect.any(String), Expires: 'Unknown',
    });
    const html = dialog(offer);
    expect(html).toContain('verified buyers worldwide');
    expect(html).toContain('Future edits stay listed');
    expect(html).toContain('Confirm listing');
    expect(html).not.toMatch(/private-|private@|local-rice/);
    const withdrawal = dialog(listed);
    expect(withdrawal).toContain('Confirm hiding');
    expect(withdrawal).toContain('stays published in River workspace');
    expect(withdrawal).not.toContain('Confirm listing');
  });

  it('lists only on confirmation, using exactly the revision and requested visibility', async () => {
    const send = vi.fn().mockResolvedValue(listed);
    expect(await changeMarketplace(offer, send)).toBe(listed);
    expect(send.mock.calls).toEqual([[{ listed: true, expected_revision: 'private-r1' }]]);
    expect(offer.marketplace).toBeUndefined();
    const hide = vi.fn().mockResolvedValue({ ...offer, marketplace: false, source_revision: 'hidden-r3' });
    expect((await changeMarketplace(listed, hide)).marketplace).toBe(false);
    expect(hide.mock.calls).toEqual([[{ listed: false, expected_revision: 'public-r2' }]]);
  });

  it.each([{ offer_id: 'other' }, { supplier_id: 'other' }, { marketplace: false },
    { marketplace: undefined }, { source_revision: offer.source_revision }, { source_revision: '' }])(
    'rejects mismatched responses %o', async patch => {
      await expect(changeMarketplace(offer, async () => ({ ...listed, ...patch }))).rejects.toThrow(/verify/);
    });

  it('shows progress and replaces confirmation with refresh after a stale or uncertain result', async () => {
    expect(dialog(offer, 'Listing offer…')).toContain('Listing offer…');
    for (const status of [409, 503]) {
      const send = vi.fn().mockRejectedValue(Object.assign(Error('Unavailable'), { status }));
      await expect(changeMarketplace(listed, send)).rejects.toThrow(/Refresh/);
      expect(send).toHaveBeenCalledTimes(1);
    }
    const failed = dialog(listed, '', 'This product changed.');
    expect(failed).toContain('Refresh catalogue');
    expect(failed).not.toContain('marketplace-confirm');
  });
});
