import { profiles, type Edit, type Profile } from './supplierCatalogue';
import type { SupplierDraftEvent } from './Voice';

export const listingLabels = {
  supplier_name: 'Supplier name', product_name: 'Product name', quantity: 'Available stock',
  unit: 'Unit', price: 'Price per unit', currency: 'Currency', profile_id: 'Business profile',
  lead_days: 'Lead time', expires_at: 'Expiry',
};
export type ListingField = keyof typeof listingLabels;
export type Listing = {
  manual: Partial<Record<ListingField, true>>;
  snapshot?: SupplierDraftEvent;
};
const fields = Object.keys(listingLabels) as ListingField[];

export function manualChanges(listing: Listing, patch: Partial<Edit>): Listing {
  const manual = { ...listing.manual };
  for (const key of fields) if (Object.hasOwn(patch, key)) manual[key] = true;
  return { ...listing, manual };
}

// The assistant supplies a calendar day. The form displays a local timestamp
// and productInput converts it to an instant only when review is requested.
function endOfDay(day?: string) {
  if (!day || !/^\d{4}-\d{2}-\d{2}$/.test(day)) return '';
  const date = new Date(day);
  return Number.isFinite(date.getTime()) && date.toISOString().startsWith(day) ? day + 'T23:59:59' : '';
}

export function applyListing(value: Edit, manual: Listing['manual'], event: SupplierDraftEvent) {
  const next = { ...value };
  // A complete snapshot can retract an earlier value. Only these fields belong
  // to the assistant. Identity, evidence, attributes and observation stay local.
  for (const key of fields) {
    if (manual[key]) continue;
    if (key === 'expires_at') {
      next.expires_at = endOfDay(event.fields.expires_on);
      continue;
    }
    const raw = event.fields[key];
    const text = typeof raw === 'string' ? raw.trim() : '';
    if (key === 'profile_id') next.profile_id = Object.hasOwn(profiles, text) ? text as Profile : 'general';
    else next[key] = text;
  }
  return next;
}

export function listingGaps(value: Edit) {
  return fields.filter(key => key !== 'profile_id' && key !== 'expires_at' && !value[key].trim());
}
