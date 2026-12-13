import type { SupplierBatchEvent } from './Voice';
import type { Session } from './api';
import { digest, evidenceChanged, localTime, message, productInput, profiles, startEdit,
  type Draft, type Edit, type Evidence, type Offer, type Product } from './supplierCatalogue';
import { applyListing, listingLabels, type Listing, type ListingField } from './supplierListing';

export type BatchRow = {
  edit: Edit;
  issue: string;
  required?: string[];
  selected?: boolean;
  published?: boolean;
  pending?: Pick<Draft, 'offer_id' | 'draft_id'>;
};

export function reviewRow(edit: Edit, supplierId: string, required: string[] = []): BatchRow {
  let issue = '';
  try {
    const gaps = required.map(key => key === 'expires_on' ? 'expires_at' : key)
      .filter(key => Object.hasOwn(listingLabels, key) && !edit[key as ListingField].trim())
      .filter(key => {
        if (key === 'certifications' || key === 'upload_ready') return edit.certified === 'yes';
        if (key === 'interstate_days') return edit.interstate === 'yes';
        if (key === 'international_days' || key === 'export_countries') return edit.international === 'yes';
        return true;
      });
    if (gaps.length) throw Error('Complete ' + gaps.map(key => listingLabels[key as ListingField]).join(', ') + '.');
    productInput(edit, supplierId);
  } catch (error) { issue = message(error); }
  return { edit, issue, required };
}

export function voiceRows(event: SupplierBatchEvent, supplierId: string, first?: { value: Edit; listing: Listing }) {
  if (event.rows.length < 2 || event.rows.length > 12) throw Error('Use 2 to 12 products per conversation.');
  // Keep hand-entered evidence and attributes with their named product, even if speech reordered the rows.
  const name = first?.value.product_name.trim().toLowerCase();
  const matches = event.rows.filter(row => name && row.fields.product_name?.trim().toLowerCase() === name);
  const rows = event.rows.map(row => {
    const local = matches.length === 1 && row === matches[0] ? first : undefined;
    const edit = applyListing(local?.value ?? startEdit(''), local?.listing.manual ?? {},
      { ...row, type: 'supplier_draft' });
    const result = reviewRow(edit, supplierId, [...new Set([...row.missing, ...(row.invalid ?? [])])]);
    if (row.invalid?.length || row.missing.length) result.issue ||= row.summary || 'Review the missing details.';
    return result;
  });
  if (first && matches.length !== 1 && (Object.keys(first.listing.manual).length ||
      first.value.evidence_ids.length || first.value.rows.length || first.value.observed_at)) {
    rows.unshift(reviewRow(first.value, supplierId));
  }
  return rows;
}

export type InventoryRead = {
  source: { name: string; host: string; read_at: string; total: number; skipped: number; stock_basis: string };
  items: { sku: string; product_name: string; quantity: string; unit: string }[];
};

// Inventory rows record their source item, so a second read does not add the same product again.
const inventorySku = 'inventory_sku';
export function inventoryRows(read: InventoryRead, supplierId: string, name: string, current: BatchRow[], offers: Offer[]) {
  const taken = new Set([
    ...current.map(row => row.edit.rows.find(pair => pair.key === inventorySku)?.value),
    ...offers.map(offer => offer.attributes[inventorySku]),
  ].filter((sku): sku is string => !!sku).map(sku => sku.toLowerCase()));
  const rows: BatchRow[] = [];
  let existing = 0;
  for (const item of read.items) {
    if (taken.has(item.sku.toLowerCase())) { existing++; continue; }
    taken.add(item.sku.toLowerCase());
    const edit: Edit = {
      ...startEdit(name), product_name: item.product_name, quantity: item.quantity, unit: item.unit,
      price: '', observed_at: localTime(read.source.read_at),
      rows: [{ key: inventorySku, value: item.sku }, { key: 'inventory_source', value: read.source.name }],
    };
    // The source has no selling price, so every row waits for one.
    rows.push(reviewRow(edit, supplierId, name.trim() ? ['price'] : ['price', 'supplier_name']));
  }
  return { rows, existing };
}

function productSignature(product: Product) {
  return JSON.stringify([product.supplier_id, product.supplier_name, product.product_name, product.profile_id,
    product.quantity, product.unit, product.price_minor, product.currency, product.lead_days, product.observed_at,
    product.expires_at, Object.entries(product.attributes).sort(), [...product.evidence_ids].sort()]);
}

// A second import can include products from a previous, partly successful review.
export function appendRows(current: BatchRow[], incoming: BatchRow[], supplierId: string, offers: Offer[] = []) {
  function signature({ edit }: BatchRow) {
    try {
      return productSignature(productInput(edit, supplierId));
    } catch {
      const { publishKey, ...values } = edit;
      return JSON.stringify(values);
    }
  }
  const seen = new Set(current.map(signature));
  for (const offer of offers) seen.add(productSignature(offer));
  const added = incoming.filter(row => {
    const key = signature(row);
    if (seen.has(key) && !row.issue) return false;
    seen.add(key);
    return true;
  });
  if (current.length + added.length > 500) throw Error('Review up to 500 rows at once. Remove finished rows first.');
  return [...current, ...added];
}

const prefix = 'supplier.batch.v1.';
export function batchKey(session: Pick<Session, 'workspace_id' | 'uid'>, supplierId: string) {
  return prefix + JSON.stringify([session.uid, session.workspace_id, supplierId]);
}
export function saveBatch(key: string, rows: BatchRow[]) {
  try {
    const drafts = rows.filter(row => !row.published);
    if (drafts.length) sessionStorage.setItem(key, JSON.stringify(drafts.map(row => ({ ...row, selected: false }))));
    else sessionStorage.removeItem(key);
    return true;
  } catch { return false; }
}
export function restoreBatch(key: string): BatchRow[] {
  try {
    const rows: BatchRow[] = JSON.parse(sessionStorage.getItem(key) || '[]');
    if (!Array.isArray(rows) || rows.length > 500) return [];
    const template = startEdit('');
    return rows.filter(({ edit, issue, pending, required }) => typeof issue === 'string' &&
      Object.keys(template).every(key => typeof template[key as keyof Edit] !== 'string' || typeof edit[key as keyof Edit] === 'string') &&
      Object.hasOwn(profiles, edit.profile_id) && Array.isArray(edit.rows) && edit.rows.every(pair =>
        typeof pair.key === 'string' && typeof pair.value === 'string') &&
      Array.isArray(edit.evidence_ids) && edit.evidence_ids.every(id => typeof id === 'string') &&
      (!required || (Array.isArray(required) && required.every(k => typeof k === 'string'))) &&
      (!pending || (typeof pending.offer_id === 'string' && typeof pending.draft_id === 'string')))
      .map(row => ({ ...row, selected: false }));
  } catch { return []; }
}

// The app removes its workspace marker before navigating away on sign-out.
export function clearSignedOutBatches() {
  try {
    if (sessionStorage.getItem('workspace')) return;
    for (let i = sessionStorage.length - 1; i >= 0; i--) {
      const key = sessionStorage.key(i);
      if (key?.startsWith(prefix)) sessionStorage.removeItem(key);
    }
  } catch { /* Tab storage can be unavailable. */ }
}
if (typeof window !== 'undefined') window.addEventListener('pagehide', clearSignedOutBatches);

export function selectable(row: BatchRow) {
  return !row.published && (!row.issue || !!row.pending);
}

type BatchActions = {
  draft: (body: Product & { idempotency_key: string }) => Promise<Draft>;
  publish: (offerId: string, body: { draft_id: string; idempotency_key: string; expected_revision: null }) => Promise<Offer>;
  update: (rows: BatchRow[], offer?: Offer) => void;
  progress: (text: string) => void;
  active: () => boolean;
};

export async function publishSelected(rows: BatchRow[], supplierId: string, files: Evidence[], actions: BatchActions) {
  const current = [...rows];
  const selected = rows.filter(row => row.selected && selectable(row));
  const evidence = new Map(files.filter(file => file.supplier_id === supplierId).map(file => [file.file_id, file]));
  for (const [index, row] of selected.entries()) {
    if (!actions.active()) return;
    const position = rows.indexOf(row);
    const { edit } = row;
    const step = (index + 1) + ' of ' + selected.length + ' · ' + edit.product_name;
    let pending = row.pending;
    try {
      if (!pending) {
        const body = productInput(edit, supplierId);
        actions.progress('Checking draft ' + step);
        const revisions = body.evidence_ids.map(id => evidence.get(id)?.source_revision);
        const key = await digest(JSON.stringify([edit.publishKey, body, revisions]));
        if (!actions.active()) return;
        const draft = await actions.draft({ ...body, idempotency_key: key });
        if (draft.supplier_id !== supplierId || !draft.offer_id || !draft.draft_id)
          throw Error('Draft does not match this supplier.');
        if (draft.invalid_evidence_ids?.length || evidenceChanged(draft, evidence) ||
            JSON.stringify(draft.evidence_ids) !== JSON.stringify(body.evidence_ids))
          throw Error('Review the linked documents and their current revisions.');
        if (!actions.active()) return;
        // Persist the exact publication target before sending. Lost replies must never create another offer.
        pending = { offer_id: draft.offer_id, draft_id: draft.draft_id };
        current[position] = { ...row, pending };
        actions.update([...current]);
      }
      actions.progress('Publishing ' + step);
      const result = await actions.publish(pending.offer_id, {
        draft_id: pending.draft_id, expected_revision: null, idempotency_key: edit.publishKey,
      });
      if (result.supplier_id !== supplierId || result.offer_id !== pending.offer_id || !result.source_revision)
        throw Error('Unexpected publication response.');
      current[position] = { edit, issue: '', published: true };
      actions.update([...current], result);
    } catch (error) {
      const status = error instanceof Error && 'status' in error ? Number(error.status) : 0;
      if (status === 422 || status === 400) pending = undefined;
      const issue = pending ? 'Publication unconfirmed. Retry the same row or check the catalogue.' :
        message(error).replace(/\[object Object\].*/, 'Check the product details.');
      current[position] = { ...row, issue, selected: false, pending };
      actions.update([...current]);
      if ([401, 403, 429].includes(status) || status >= 500 || error instanceof TypeError) break;
    }
  }
}
