import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { CatalogueResults, filterCatalogue, OfferInfo, type Offer } from './Buyer';
import type { CatalogueMatch } from './Voice';
import type { Session } from './api';

const session: Session = {
  uid: 'buyer', email: '', workspace_id: 'demo', workspace_name: 'Demo', roles: ['buyer'],
  supplier_ids: ['own'], voice: true, extraction: false,
};
const local: Offer = {
  offer_id: 'rice', supplier_id: 'mill', supplier_name: 'River Mill', product_name: 'Basmati Rice',
  profile_id: 'food', unit: 'kg', quantity: '100', price_minor: 7450, currency: 'INR', lead_days: 3,
  source_revision: 'revision-private', attributes: {contact: 'private@example.test'}, evidence_ids: ['private-file'],
  observed_at: null, expires_at: null, published_at: '2026-12-01T00:00:00Z',
};
// Include unexpected private data to make sure the public view never renders it.
const global: Offer = {
  ...local, marketplace: true, offer_id: 'market_opaque', supplier_id: 'other', supplier_name: 'Valley Grains',
};
const now = Date.parse('2026-12-13T00:00:00Z');

describe('Buyer marketplace', () => {
  it('shows stated coverage and the destination estimate separately from local timing', () => {
    const offer: Offer = { ...global, attributes: { ...global.attributes, origin_city: 'Pune',
      origin_country: 'India', interstate: 'yes', interstate_days: '5', international: 'no' },
      delivery_route: 'interstate', delivery_status: 'estimated', delivery_days: 5 };
    const html = renderToStaticMarkup(<OfferInfo session={session} offer={offer} />);
    expect(html).toContain('Pune, India');
    expect(html).toContain('5 days · interstate estimate');
    expect(html).toContain('International · unavailable');
    expect(html).not.toMatch(/private@example|3 days lead time/);
  });

  it('combines both sources, excluding own, duplicate and expired offers', () => {
    const offers = [local, global, { ...local, offer_id: 'own-rice', supplier_id: 'own' },
      { ...local, offer_id: 'expired', expires_at: new Date(now).toISOString() }, global];
    expect(filterCatalogue(offers, session.supplier_ids, '', 'all', now)).toEqual({
      matches: [local, global], counts: { all: 2, workspace: 1, global: 1 },
    });
  });

  it('filters by source and visible product, profile and supplier terms only', () => {
    const filter = (text: string, scope: 'all' | 'workspace' | 'global') =>
      filterCatalogue([local, global], [], text, scope, now);
    expect(filter('  rice  VALLEY food ', 'global').matches).toEqual([global]);
    expect(filter('basmati', 'workspace').matches).toEqual([local]);
    expect(filter('river', 'global').matches).toEqual([]);
    expect(filter('private@example.test', 'all').matches).toEqual([]);
    expect(filter('kg', 'all').counts).toEqual({all: 2, workspace: 1, global: 1});
  });

  it('keeps private metadata out of global results, reviews and saved drafts', () => {
    for (const props of [{}, {expanded: true}, {expanded: true, historical: true}]) {
      const html = renderToStaticMarkup(<OfferInfo session={session} offer={global} {...props} />);
      expect(html).toContain('Global marketplace');
      expect(html).toContain('Valley Grains');
      expect(html).toContain('Basmati Rice');
      expect(html).toContain('74.50');
      expect(html).not.toMatch(/private@example|private-file|View evidence|revision-private|market_opaque/);
    }
  });

  it('preserves workspace provenance and the evidence viewer', () => {
    const html = renderToStaticMarkup(<OfferInfo session={session} offer={local} expanded />);
    expect(html).toContain('Workspace');
    expect(html).toContain('revision-private');
    expect(html).toContain('private-file');
    expect(html).toContain('View evidence');
  });

  it('labels preliminary matches and never advertises restricted evidence on public offers', () => {
    const offers: CatalogueMatch[] = [
      { ...global, offer_id: 'market_opaque', evidence_count: 9 },
      { ...global, offer_id: undefined, evidence_count: 8 },
      { ...local, offer_id: undefined, evidence_count: 1 },
    ];
    const html = renderToStaticMarkup(<CatalogueResults lookup={{
      type: 'catalogue', product: 'Rice', offers, summary: 'Two published offers',
    }} />);
    expect(html.match(/Global marketplace/g)).toHaveLength(2);
    expect(html).toContain('Workspace');
    expect(html).toContain('1 attached');
    expect(html).not.toMatch(/[89] attached|market_opaque/);
  });
});
