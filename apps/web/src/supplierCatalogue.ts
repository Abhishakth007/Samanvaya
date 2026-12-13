import { minorUnits, priceText } from './money';
export type Fields = Record<string, string>;
export const profiles = {
  general: ['category', 'specification'],
  textiles: ['composition', 'gsm', 'width', 'batch'],
  food: ['ingredients', 'allergens', 'shelf_life', 'storage', 'batch'],
};
export type Profile = keyof typeof profiles;
export type Product = {
  supplier_id: string;
  supplier_name: string;
  product_name: string;
  profile_id: Profile;
  quantity: string;
  unit: string;
  price_minor: number;
  currency: string;
  lead_days: number | null;
  attributes: Fields;
  evidence_ids: string[];
  observed_at: string | null;
  expires_at: string | null;
};
type Snapshot = Product & { offer_id: string; evidence_revisions: Fields; invalid_evidence_ids?: string[] };
export type Offer = Snapshot & { source_revision: string; published_at: string; marketplace?: boolean };
export type Draft = Snapshot & { draft_id: string };
export type Evidence = {
  file_id: string;
  name: string;
  supplier_id: string;
  scope: string;
  reference: string;
  status: 'uploaded' | 'published';
  source_revision: string;
  fields: Fields;
};
export function evidenceChanged(snapshot: Pick<Snapshot, 'evidence_ids' | 'evidence_revisions'>,
  current: ReadonlyMap<string, Evidence>) {
  return snapshot.evidence_ids.some(id => {
    const file = current.get(id);
    return file?.status !== 'published' || file.source_revision !== snapshot.evidence_revisions?.[id];
  });
}
export function label(key: string) {
  return key === 'gsm' ? 'GSM' : key.replaceAll('_', ' ').replace(/^./, c => c.toUpperCase());
}
const timestamp = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'medium' });
export function stamp(value: string | null) {
  return value ? timestamp.format(new Date(value)) : 'Unknown';
}
export function localTime(value: string | null) {
  if (!value) return '';
  const d = new Date(value);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19);
}
export function money(p: Product) {
  return p.currency + ' ' + priceText(p.price_minor, p.currency);
}
export function stockText(p: Product) {
  const [whole, fraction] = p.quantity.split('.');
  const count = BigInt(whole).toLocaleString('en-IN') + (fraction ? '.' + fraction : '');
  return count + ' ' + (p.unit === 'piece' && !/^0*1(\.0+)?$/.test(p.quantity) ? 'pieces' : p.unit);
}

// The preview is deliberately limited to the fields shared across workspaces.
export function marketplaceDetails(offer: Offer): Fields {
  return {
    Supplier: offer.supplier_name,
    Product: offer.product_name,
    Profile: label(offer.profile_id) + ' v1',
    Stock: stockText(offer),
    'Unit price': money(offer) + ' per ' + offer.unit,
    'Lead time': offer.lead_days == null ? 'Unknown' : offer.lead_days + (offer.lead_days === 1 ? ' day' : ' days'),
    Observed: stamp(offer.observed_at),
    Published: stamp(offer.published_at),
    Expires: stamp(offer.expires_at),
  };
}

export async function changeMarketplace(offer: Offer,
  send: (body: { listed: boolean; expected_revision: string }) => Promise<Offer>) {
  const listed = offer.marketplace !== true;
  const updated = await send({ listed, expected_revision: offer.source_revision }).catch(error => {
    const status = error?.status;
    if (status === 409) throw Error('This product changed. Refresh the catalogue and review the latest version.');
    if (status === 401 || status === 403) throw Error('You no longer have access to change this listing. Check your session and workspace.');
    throw Error('Could not confirm the visibility change. Refresh the catalogue to check the current listing.');
  });
  if (updated?.offer_id !== offer.offer_id || updated.supplier_id !== offer.supplier_id ||
      updated.marketplace !== listed || !updated.source_revision || updated.source_revision === offer.source_revision) {
    throw Error('Could not verify the updated marketplace listing.');
  }
  return updated;
}

export function message(error: unknown) {
  if (error instanceof Error && 'status' in error && error.status === 409)
    return 'This record changed. Close this window and refresh the catalogue before reviewing the latest version.';
  return error instanceof Error ? error.message : 'Could not complete this action. Please try again.';
}

export type Pair = { key: string; value: string; source?: string; custom?: boolean };
export function pairs(fields: Fields): Pair[] {
  return Object.entries(fields).map(([key, value]) => ({ key, value }));
}
export function toFields(rows: Pair[]) {
  const entries = rows.map(({ key, value }) => [key.trim(), value.trim()]).filter(([, value]) => value);
  if (entries.some(([key]) => !key)) throw Error('Give each value a field name.');
  if (entries.length > 64 || entries.some(([key, value]) => Array.from(key).length > 80 || Array.from(value).length > 1000))
    throw Error('Use up to 64 fields, with names up to 80 characters and values up to 1,000 characters.');
  if (entries.some(([key]) => key.startsWith('__') && key.endsWith('__')))
    throw Error('Choose a field name without surrounding double underscores.');
  if (new Set(entries.map(([key]) => key.toLowerCase())).size !== entries.length)
    throw Error('Use a different name for each field.');
  return Object.fromEntries(entries) as Fields;
}
export type Edit = {
  publishKey: string;
  product_name: string;
  supplier_name: string;
  profile_id: Profile;
  quantity: string;
  unit: string;
  price: string;
  currency: string;
  lead_days: string;
  observed_at: string;
  expires_at: string;
  evidence_ids: string[];
  rows: Pair[];
};
export function startEdit(name: string, p?: Offer): Edit {
  return {
    publishKey: crypto.randomUUID(),
    supplier_name: p?.supplier_name ?? name, product_name: p?.product_name ?? '', profile_id: p?.profile_id ?? 'general',
    quantity: p?.quantity ?? '', unit: p?.unit ?? 'piece', price: p ? priceText(p.price_minor, p.currency) : '',
    currency: p?.currency ?? 'INR', lead_days: p?.lead_days?.toString() ?? '',
    observed_at: localTime(p?.observed_at ?? null), expires_at: localTime(p?.expires_at ?? null),
    evidence_ids: p?.evidence_ids ?? [], rows: pairs(p?.attributes ?? {}),
  };
}
export function productInput(edit: Edit, supplier_id: string, original?: Offer): Product {
  const clean = (s: string) => s.trim();
  const { profile_id, quantity, lead_days, evidence_ids } = edit;
  const currency = clean(edit.currency).toUpperCase();
  if (![edit.product_name, edit.supplier_name, edit.unit].every(s => clean(s)))
    throw Error('Enter a product, supplier name and unit.');
  if (evidence_ids.length > 32) throw Error('Link up to 32 documents.');
  if (!Object.hasOwn(profiles, profile_id)) throw Error('Choose general, textiles or food.');
  if (!/^\d{1,18}(\.\d{1,9})?$/.test(quantity)) throw Error('Enter non-negative stock with up to 18 digits and 9 decimal places.');
  if (lead_days && (!/^\d+$/.test(lead_days) || Number(lead_days) > 36500))
    throw Error('Lead time must be a whole number of days from 0 to 36,500.');
  const date = (s: string, previous?: string | null) =>
    previous && localTime(previous) === s ? previous : s ? new Date(s).toISOString() : null;
  const observed_at = date(edit.observed_at, original?.observed_at);
  const expires_at = date(edit.expires_at, original?.expires_at);
  if (observed_at && expires_at && Date.parse(expires_at) <= Date.parse(observed_at))
    throw Error('Expiry must be after the observation time.');
  return {
    supplier_id, supplier_name: clean(edit.supplier_name), product_name: clean(edit.product_name),
    profile_id, quantity, unit: clean(edit.unit), price_minor: minorUnits(clean(edit.price), currency),
    currency, lead_days: lead_days ? Number(lead_days) : null, observed_at, expires_at,
    evidence_ids, attributes: toFields(edit.rows),
  };
}

// CSV rows stay local until the supplier opens a row and requests a draft.
export const columns = ['product_name', 'quantity', 'unit', 'price', 'currency', 'supplier_name', 'profile_id', 'lead_days'];
export type ImportRow = { row: number; edit: Edit; issue: string; published?: boolean; unconfirmed?: boolean };

export function parseCsv(text: string, supplierId: string, name: string): ImportRow[] {
  const records: string[][] = [];
  let record: string[] = [], field = '', quoted = false, closed = false;
  for (let i = 0; i <= text.length; i++) {
    const c = text[i] ?? '\n';
    if (quoted) {
      if (c !== '"') field += c;
      else if (text[i + 1] === '"') { field += '"'; i++; }
      else { quoted = false; closed = true; }
    } else if (c === ',' || c === '\r' || c === '\n') {
      record.push(field.trim().replace(/\r\n?/g, '\n'));
      field = '';
      closed = false;
      if (c !== ',') {
        if (record.some(Boolean)) records.push(record);
        record = [];
      }
    } else if (c === '"' && !field && !closed) quoted = true;
    else if (c === '"' || closed) throw Error('Check quotation marks in the CSV.');
    else field += c;
  }
  if (quoted) throw Error('The last quoted value is incomplete.');
  const keys = records.shift()?.map(k => k.toLowerCase().replace(/\s+/g, '_')) ?? [];
  if (!records.length || !['product_name', 'quantity', 'price'].every(key => keys.includes(key)))
    throw Error('Include product_name, quantity and price headers and at least one product.');
  if (new Set(keys).size !== keys.length || keys.some(k => !columns.includes(k) && !/^attribute\..+/.test(k)))
    throw Error('Use unique template headers and prefix custom columns with “attribute.”');
  if (records.length > 500) throw Error('Import up to 500 products at a time.');
  return records.map((cells, index) => {
    if (cells.length !== keys.length) throw Error('Check the number of columns in row ' + (index + 2) + '.');
    const data = Object.fromEntries(keys.map((key, i) => [key, cells[i]]));
    const profile = data.profile_id?.toLowerCase() || 'general';
    if (!Object.hasOwn(profiles, profile)) throw Error('Unknown business profile in row ' + (index + 2) + '.');
    const edit: Edit = {
      ...startEdit(data.supplier_name?.replaceAll('\n', ' ') || name),
      product_name: data.product_name.replaceAll('\n', ' '), quantity: data.quantity,
      unit: data.unit?.replaceAll('\n', ' ') || 'piece', price: data.price, currency: data.currency?.toUpperCase() || 'INR',
      profile_id: profile as Profile, lead_days: data.lead_days ?? '',
      rows: keys.filter(key => key.startsWith('attribute.')).map(key => ({ key: key.slice(10), value: data[key] })),
    };
    let issue = '';
    try {
      const product = productInput(edit, supplierId);
      if ([product.product_name, product.supplier_name].some(s => Array.from(s).length > 200))
        throw Error('Use up to 200 characters for product and supplier names.');
      if (Array.from(product.unit).length > 40) throw Error('Use up to 40 characters for the unit.');
      if ([data.product_name, data.supplier_name, data.unit].some(s => s?.includes('\n')))
        throw Error('Keep names and units on a single line.');
    } catch (error) { issue = message(error); }
    return { row: index + 2, edit, issue };
  });
}

export async function digest(data: ArrayBuffer | string) {
  const bytes = typeof data === 'string' ? new TextEncoder().encode(data) : data;
  const hash = await crypto.subtle.digest('SHA-256', bytes);
  return Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, '0')).join('');
}

// Remember only opaque IDs for unresolved writes. Reloading or closing a dialog
// must not turn a retry into a second upload or a second published offer.
const pending = new Map<string, string>();
export async function retryIdentity(session: { uid: string; workspace_id: string }, action: 'offer' | 'upload',
  payload: unknown, proposed: string = crypto.randomUUID()) {
  const hash = await digest(JSON.stringify([session.workspace_id, session.uid, action, payload]));
  const storageKey = 'supplier.pending.' + hash;
  let saved = pending.get(storageKey);
  try { saved ??= sessionStorage.getItem(storageKey) ?? undefined; } catch { /* Storage can be unavailable. */ }
  const key = saved ?? proposed;
  return {
    key,
    draftKey: await digest(JSON.stringify([key, hash])),
    begin() {
      pending.set(storageKey, key);
      try { sessionStorage.setItem(storageKey, key); } catch { /* Keep the in-memory fallback. */ }
    },
    complete() {
      pending.delete(storageKey);
      try { sessionStorage.removeItem(storageKey); } catch { /* Storage can be unavailable. */ }
    },
  };
}

export async function submitWrite<T>(retry: Awaited<ReturnType<typeof retryIdentity>>, send: () => Promise<T>,
  unconfirmed?: () => void) {
  retry.begin();
  try {
    const result = await send();
    retry.complete();
    return result;
  } catch (error) {
    const status = error instanceof Error && 'status' in error ? Number(error.status) : 0;
    if (status >= 400 && status < 500 && status !== 408 && status !== 429) {
      retry.complete();
      throw error;
    }
    unconfirmed?.();
    throw Error(message(error) + ' We could not confirm the result. Retry without changing the details.');
  }
}
