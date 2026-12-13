import { certificationLabels, deliveryLabels, profiles, type Edit, type Profile } from './supplierCatalogue';
import type { SupplierDraftEvent } from './Voice';

export const listingLabels = {
  supplier_name: 'Supplier name', product_name: 'Product name', quantity: 'Available stock',
  unit: 'Unit', price: 'Price per unit', currency: 'Currency', profile_id: 'Business profile',
  lead_days: 'Local lead time', expires_at: 'Expiry', ...deliveryLabels, ...certificationLabels,
};
export type ListingField = keyof typeof listingLabels;
export type Listing = {
  manual: Partial<Record<ListingField, true>>;
  snapshot?: SupplierDraftEvent;
  baseline?: Edit;
};
const fields = Object.keys(listingLabels) as ListingField[];

export function manualChanges(listing: Listing, patch: Partial<Edit>): Listing {
  const manual = { ...listing.manual };
  for (const key of fields) if (Object.hasOwn(patch, key)) manual[key] = true;
  // A voice correction must not hide a route the supplier is editing by hand.
  if (manual.interstate_days) manual.interstate = true;
  if (manual.international_days || manual.export_countries) manual.international = true;
  if (manual.certifications || manual.upload_ready) manual.certified = true;
  return { ...listing, manual };
}

// The assistant supplies a calendar day. The form displays a local timestamp
// and productInput converts it to an instant only when review is requested.
function endOfDay(day?: string) {
  if (!day || !/^\d{4}-\d{2}-\d{2}$/.test(day)) return '';
  const date = new Date(day);
  return Number.isFinite(date.getTime()) && date.toISOString().startsWith(day) ? day + 'T23:59:59' : '';
}

export function applyListing(value: Edit, manual: Listing['manual'], event: SupplierDraftEvent, baseline?: Edit) {
  const next = { ...value };
  // A snapshot replaces voice suggestions, never the existing offer or manual edits.
  const spoken = event.fields;
  for (const key of fields) {
    if (manual[key]) continue;
    if (key === 'expires_at') {
      next.expires_at = spoken.expires_on == null ? baseline?.expires_at ?? '' : endOfDay(spoken.expires_on);
      continue;
    }
    const raw = spoken[key];
    const text = typeof raw === 'string' ? raw.trim() : baseline?.[key] ?? '';
    if (key === 'profile_id') next.profile_id = Object.hasOwn(profiles, text) ? text as Profile : 'general';
    else if (key === 'international' || key === 'interstate' || key === 'certified' || key === 'upload_ready')
      next[key] = text.toLowerCase();
    else next[key] = text;
  }
  // Never revive old estimates after a decline or a request to reconfirm timing.
  for (const route of ['interstate', 'international'] as const) {
    const days = `${route}_days` as const;
    const declined = next[route] === 'no' && !manual[route];
    if (!manual[days] && (declined || event.missing.includes(days))) next[days] = '';
    if (route === 'international' && !manual.export_countries &&
        (declined || event.missing.includes('export_countries'))) next.export_countries = '';
  }
  for (const key of ['certifications', 'upload_ready'] as const) {
    if (!manual[key] && (next.certified === 'no' || event.missing.includes(key))) next[key] = '';
  }
  return next;
}

export function listingGaps(value: Edit) {
  return fields.filter(key => key !== 'profile_id' && key !== 'expires_at' &&
    !Object.hasOwn(deliveryLabels, key) && !Object.hasOwn(certificationLabels, key) && !value[key].trim());
}

export function certificationQuestion(value: Edit) {
  if (!value.certified) return 'Does this product have any certifications?';
  if (value.certified === 'yes') {
    if (!value.certifications.trim()) return 'Which certifications does it have?';
    if (!value.upload_ready) return 'Are you willing to upload a certificate?';
  }
  return '';
}

export function deliveryQuestion(value: Edit) {
  if (!value.origin_city.trim()) return 'Which city do you ship from?';
  if (!value.origin_state.trim()) return 'Which state or province is that in?';
  if (!value.origin_country.trim()) return 'Which country do you ship from?';
  if (!value.interstate) return 'Do you deliver to other states or provinces?';
  if (value.interstate === 'yes' && !value.interstate_days.trim()) return 'How many days does interstate delivery take?';
  if (!value.international) return 'Do you ship to other countries?';
  if (value.international === 'yes') {
    if (!value.export_countries.trim()) return 'Which countries do you ship to?';
    if (!value.international_days.trim()) return 'How many days does international delivery take?';
  }
  return '';
}
