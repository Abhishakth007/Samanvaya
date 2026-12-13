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
export type CertificateCheck = {
  status: 'reference_match' | 'mismatch' | 'unsupported' | 'not_certificate' | 'unavailable';
  reference: string;
  findings: string[];
  fields: Fields;
  pages: number[];
  checked_at: string;
};
export type Evidence = {
  file_id: string;
  name: string;
  supplier_id: string;
  scope: string;
  reference: string;
  status: 'uploaded' | 'published';
  source_revision: string;
  fields: Fields;
  scan_status?: 'clean' | 'pending';
  certificate_check?: CertificateCheck | null;
};
export function requiresCorrection(file: Evidence) {
  const status = file.certificate_check?.status;
  return status === 'mismatch' || status === 'not_certificate' || status === 'unavailable';
}

export async function uploadEvidence(session: { uid: string; workspace_id: string }, supplierId: string,
  data: FormData, send: (body: FormData) => Promise<Evidence>) {
  const original = data.get('file');
  if (!(original instanceof File) || !original.size || original.size > 5 * 1024 * 1024)
    throw Error('Choose a nonempty document up to 5 MB.');
  const reference = String(data.get('reference') ?? '').trim();
  if (!reference) throw Error('Enter a company, product or batch reference.');
  data.set('reference', reference);
  data.set('supplier_id', supplierId);
  const certificate = data.get('purpose') === 'certificate';
  const claimed = certificate ? String(data.get('claimed_supplier') ?? '').trim() : '';
  if (claimed) data.set('claimed_supplier', claimed);
  else data.delete('claimed_supplier');
  const identity = [supplierId, data.get('scope'), reference, original.name, original.type,
    await digest(await original.arrayBuffer())];
  if (certificate) identity.push('certificate', claimed);
  const retry = await retryIdentity(session, 'upload', identity);
  data.set('idempotency_key', retry.key);
  return submitWrite(retry, async () => {
    try {
      const file = await send(data);
      if (file.supplier_id !== supplierId || file.scan_status !== 'clean' || (certificate && !file.certificate_check))
        throw Error('The upload response is missing the expected supplier or check results.');
      return file;
    } catch (error) {
      if (error instanceof Error && 'status' in error) {
        if (error.status === 422) throw Object.assign(Error('Upload rejected. ' +
          (error.message.includes('[object Object]') ? 'Check your file and document details.' : error.message)), { status: 422 });
        if (error.status === 503) throw Error('Document checks are temporarily unavailable.');
      }
      throw error;
    }
  });
}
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

// Mirror the public label allowlist in product/marketplace.py. Never preview raw claim text.
const sharedTypes = [
  'ISO 9001', 'ISO 9001:2015', 'ISO 14001', 'ISO 22000', 'ISO 27001',
  'ISO/IEC 27001', 'ISO 45001', 'ISO 13485', 'IATF 16949', 'FSSC 22000',
  'FSSAI', 'FSSAI Form C', 'GST', 'GST REG-06', 'AGMARK', 'HACCP', 'GMP', 'BIS', 'ISI', 'CE', 'RoHS',
  'GOTS', 'OEKO-TEX', 'OEKO-TEX STANDARD 100', 'GRS', 'FSC', 'PEFC',
  'India Organic', 'USDA Organic', 'Fairtrade', 'Halal', 'Kosher',
];
function sharedCertifications({ certified, certifications, upload_ready }: Fields): Fields {
  if (certified === 'no') return { 'Certification (unverified)': 'No' };
  if (certified !== 'yes') return {};
  const types = (certifications ?? '').split(',').map(type =>
    sharedTypes.find(name => name.toLowerCase() === type.trim().toLowerCase())).filter(Boolean);
  return {
    'Certification (unverified)': [...new Set(types)].join(', ') || 'Yes',
    ...((upload_ready === 'yes' || upload_ready === 'no') && { 'Willing to upload': label(upload_ready) }),
  };
}

// The preview is deliberately limited to the fields shared across workspaces.
export function marketplaceDetails(offer: Offer): Fields {
  const delivery = deliveryDetails(offer);
  const showDelivery = deliveryKeys.some(key => Object.hasOwn(offer.attributes, key));
  return {
    Supplier: offer.supplier_name,
    Product: offer.product_name,
    Profile: label(offer.profile_id) + ' v1',
    Stock: stockText(offer),
    'Unit price': money(offer) + ' per ' + offer.unit,
    ...(showDelivery ? delivery : { 'Lead time': delivery['Local lead time'] }),
    ...sharedCertifications(offer.attributes),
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
export const deliveryLabels = {
  origin_city: 'City', origin_state: 'State or province', origin_country: 'Country',
  interstate: 'Interstate delivery', interstate_days: 'Interstate delivery time',
  international: 'International delivery', international_days: 'International delivery time',
  export_countries: 'Destination countries',
};
type DeliveryKey = keyof typeof deliveryLabels;
const deliveryKeys = Object.keys(deliveryLabels) as DeliveryKey[];
export const certificationLabels = {
  certified: 'Certification', certifications: 'Certification types', upload_ready: 'Willing to upload',
};
type CertificationKey = keyof typeof certificationLabels;
export function otherAttributes(attributes: Fields) {
  return Object.fromEntries(Object.entries(attributes).filter(([key]) =>
    !Object.hasOwn(deliveryLabels, key) && !Object.hasOwn(certificationLabels, key)));
}

// Keep delivery out of the free-form editor. Only the API boundary uses attributes.
function deliveryValues(attributes: Fields) {
  const delivery = {} as Record<DeliveryKey, string>;
  for (const key of deliveryKeys) delivery[key] = attributes[key] ?? '';
  for (const route of ['interstate', 'international'] as const) delivery[route] = delivery[route].trim().toLowerCase();
  return delivery;
}
function editAttributes(attributes: Fields) {
  return {
    ...deliveryValues(attributes), rows: pairs(otherAttributes(attributes)),
    certified: attributes.certified?.trim().toLowerCase() ?? '',
    certifications: attributes.certifications ?? '',
    upload_ready: attributes.upload_ready?.trim().toLowerCase() ?? '',
  };
}

function validPlace(text: string) {
  return /^[\p{L}\p{M} .’'&-]{1,100}$/u.test(text) && /\p{L}/u.test(text) &&
    !/^(unknown|unspecified|unconfirmed|none|tbd|all)$/i.test(text);
}
function validDays(text: string) {
  return /^\d{1,5}$/.test(text) && Number(text) <= 36500;
}

export function deliveryDetails({ attributes, lead_days }: Pick<Product, 'attributes' | 'lead_days'>) {
  // Old custom fields might contain addresses or contact details under a place key.
  const safePlace = (text: string) => validPlace(text) &&
    !/\b(contact|phone|mobile|whatsapp|email|address|street|road|floor|apartment|warehouse|plot|pincode|private|secret)\b|[a-z]{2,}\.[a-z]{2,}/i.test(text);
  const { origin_city, origin_state, origin_country, interstate, international, export_countries } = deliveryValues(attributes);
  const days = (n: number) => n + (n === 1 ? ' day' : ' days');
  function route(status: string, time: string) {
    if (status === 'no') return 'No';
    if (status !== 'yes') return 'Unknown';
    return 'Yes · ' + (validDays(time) ? days(Number(time)) : 'Timing unknown');
  }
  const countries = export_countries.trim();
  return {
    'Ships from': [origin_city, origin_state, origin_country].filter(safePlace).join(', ') || 'Unknown',
    'Local lead time': lead_days == null ? 'Unknown' : days(lead_days),
    Interstate: route(interstate, attributes.interstate_days),
    International: route(international, attributes.international_days),
    ...(international === 'yes' && {
      Destinations: countries.toLowerCase() === 'all' ? 'All countries' :
        countries.split(',').every(c => safePlace(c.trim())) ? countries : 'Unknown',
    }),
  };
}

export type Edit = Record<DeliveryKey | CertificationKey, string> & {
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
    evidence_ids: p?.evidence_ids ?? [], ...editAttributes(p?.attributes ?? {}),
  };
}

function certificationAttributes(edit: Edit): Fields {
  const { certified, upload_ready } = edit;
  if (!['', 'yes', 'no'].includes(certified)) throw Error('Choose Yes, No or Unknown for certification.');
  if (certified !== 'yes') return { certified };
  const types = edit.certifications.split(',').map(type => type.trim());
  if (types.some(type => !/[\p{L}\p{N}]/u.test(type) || /^(yes|no|none|unknown|verified|unverified)$/i.test(type))
      || /[\r\n]/.test(edit.certifications)) throw Error('Enter each certification type on one line, separated by commas.');
  if (!['yes', 'no'].includes(upload_ready)) throw Error('Choose whether you are willing to upload a certificate.');
  return { certified, certifications: types.join(', '), upload_ready };
}

function offerAttributes(edit: Edit) {
  if (edit.rows.some(row => row.value.trim() && Object.hasOwn(certificationLabels, row.key.trim().toLowerCase())))
    throw Error('Use the certification section for certification details.');
  if (edit.rows.some(row => row.value.trim() && Object.hasOwn(deliveryLabels, row.key.trim().toLowerCase())))
    throw Error('Use the delivery section for location and shipping fields.');
  const delivery: Fields = {};
  for (const key of ['origin_city', 'origin_state', 'origin_country'] as const) {
    const place = edit[key].trim();
    if (place && !validPlace(place)) throw Error('Check ' + deliveryLabels[key].toLowerCase() + '. Use a place name up to 100 characters or leave it blank.');
    delivery[key] = place;
  }
  for (const route of ['interstate', 'international'] as const) {
    const days = `${route}_days` as const;
    const coverage = edit[route].trim().toLowerCase();
    if (coverage && coverage !== 'yes' && coverage !== 'no')
      throw Error('Choose Yes, No or Unknown for ' + route + ' delivery.');
    delivery[route] = coverage;
    if (coverage !== 'yes') continue;
    const time = edit[days].trim();
    if (!validDays(time))
      throw Error('Enter ' + route + ' delivery time in whole days from 0 to 36,500.');
    delivery[days] = time;
    if (route === 'international') {
      const countries = edit.export_countries.split(',').map(country => country.trim());
      const all = countries.length === 1 && countries[0].toLowerCase() === 'all';
      if (!all && !countries.every(validPlace))
        throw Error('Enter destination countries separated by commas or enter “all” on its own.');
      delivery.export_countries = all ? 'all' : countries.join(', ');
    }
  }
  return toFields([...edit.rows, ...pairs(delivery), ...pairs(certificationAttributes(edit))]);
}

export function productInput(edit: Edit, supplier_id: string, original?: Offer): Product {
  const clean = (s: string) => s.trim();
  const { profile_id, quantity, lead_days, evidence_ids } = edit;
  const currency = clean(edit.currency).toUpperCase();
  if (![edit.product_name, edit.supplier_name, edit.unit].every(s => clean(s)))
    throw Error('Enter a product, supplier name and unit.');
  if ([edit.product_name, edit.supplier_name].some(s => Array.from(clean(s)).length > 200))
    throw Error('Use up to 200 characters for product and supplier names.');
  if (Array.from(clean(edit.unit)).length > 40) throw Error('Use up to 40 characters for the unit.');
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
    evidence_ids, attributes: offerAttributes(edit),
  };
}

// CSV rows stay local until the supplier selects them for publication.
export const columns = ['product_name', 'quantity', 'unit', 'price', 'currency', 'supplier_name', 'profile_id', 'lead_days'];
export type ImportRow = { row: number; edit: Edit; issue: string };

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
      ...editAttributes(Object.fromEntries(keys.filter(key => key.startsWith('attribute.'))
        .map(key => [key.slice(10), data[key]]))),
    };
    let issue = '';
    try {
      productInput(edit, supplierId);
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
