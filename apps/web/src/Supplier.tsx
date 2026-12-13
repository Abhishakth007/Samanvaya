import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { api, download, type Session } from './api';
import BotMotion, { useReducedMotion } from './BotMotion';
import { SupplierVoice, type SupplierDraftEvent } from './Voice';
import { applyListing, deliveryQuestion, listingGaps, listingLabels, manualChanges, type Listing, type ListingField } from './supplierListing';
import {
  changeMarketplace, columns, deliveryDetails, deliveryLabels, digest, evidenceChanged, label, localTime,
  marketplaceDetails, message, money, otherAttributes, parseCsv, productInput, profiles, retryIdentity,
  stamp, startEdit, stockText, submitWrite, toFields,
  type Draft, type Edit, type Evidence, type Fields, type ImportRow, type Offer, type Pair, type Profile,
} from './supplierCatalogue';
import './supplier.css';

type Extraction = {
  extraction_id: string;
  file_id: string;
  source_revision: string;
  suggested_fields: Record<string, unknown>;
  page_references: Record<string, number[]>;
  uncertain_fields: string[];
};

const icons = {
  add: 'M12 5v14M5 12h14',
  upload: 'M12 16V3m-5 5 5-5 5 5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
  download: 'M12 3v13m-5-5 5 5 5-5M4 17v2a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2',
  close: 'M6 6l12 12M6 18 18 6',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6',
  globe: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM3 12h18M12 3c-5 5-5 13 0 18 5-5 5-13 0-18Z',
  pin: 'M20 10c0 5-8 12-8 12s-8-7-8-12a8 8 0 1 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3',
  refresh: 'M20 10a8 8 0 1 0-1 6M20 4v6h-6',
  file: 'M6 2h8l5 5v15H5V2h1m8 0v6h5M9 12h6m-6 4h4',
  box: 'M3 7l9-5 9 5v10l-9 5-9-5Zm0 0 9 5 9-5m-9 5v10M7.5 4.5l9 5',
  edit: 'm4 16 12-12a2.8 2.8 0 0 1 4 4L8 20l-5 1Zm10-10 4 4',
  pause: 'M8 5v14m8-14v14',
  play: 'M7 4v16l12-8Z',
};
function Icon({ name }: { name: keyof typeof icons }) {
  return <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={icons[name]} /></svg>;
}

function FieldsEditor({ rows, onChange, extraction }: {
  rows: Pair[]; onChange: (rows: Pair[]) => void; extraction?: Extraction;
}) {
  const id = useId();
  function update(i: number, patch: Partial<Pair>) {
    onChange(rows.map((row, index) => i === index ? { ...row, ...patch } : row));
  }
  return <>
    {rows.map(({ key, value, source }, i) => {
      const pages = source && extraction && Object.hasOwn(extraction.page_references, source)
        ? extraction.page_references[source] : undefined;
      const uncertain = source && extraction?.uncertain_fields.includes(source);
      const sourceId = source && extraction ? id + '-' + i : undefined;
      return <div key={i} className="sp-pair">
        <input aria-label={'Field name ' + (i + 1)} placeholder="Field name" value={key}
          onChange={e => update(i, { key: e.target.value })} />
        <textarea aria-label={'Value for ' + (key || 'field ' + (i + 1))} placeholder="Value" value={value}
          aria-describedby={sourceId} rows={value.length > 45 || value.includes('\n') ? 3 : 1}
          onChange={e => update(i, { value: e.target.value })} />
        <button type="button" className="sp-icon" aria-label={'Remove ' + (key || 'field ' + (i + 1))}
          onClick={() => onChange(rows.filter((_, index) => index !== i))}><Icon name="close" /></button>
        {sourceId && <small id={sourceId}>{source} · {pages?.length ? 'Page ' + pages.join(', ') : 'No page reference'}
          {uncertain && <strong className="sp-warning"> · Uncertain</strong>}</small>}
      </div>;
    })}
    <button type="button" className="sp-link" onClick={() => onChange([...rows, { key: '', value: '' }])}>
      <Icon name="add" />Add field</button>
  </>;
}

const extractionTask = 'Extracting suggested fields…';
const documentProfileVersion = 1;
type DocumentStage = 'off' | 'idle' | 'pending' | Extraction;

function DocumentsAgent({ stage }: { stage: DocumentStage }) {
  const [paused, setPaused] = useState(false);
  const reduced = useReducedMotion();
  const result = typeof stage === 'object' ? stage : null;
  const action = result ? 'report' : stage === 'pending' ? 'work' : 'rest';
  const status = typeof stage === 'object' ? 'Draft ready' : { pending: 'Requested', off: 'Off', idle: 'Idle' }[stage];
  const count = result ? Object.keys(result.suggested_fields).length : 0;
  const motionLabel = paused ? 'Resume agent animation' : 'Pause agent animation';
  return <section className="sp-agent" data-action={action} aria-label="Document extraction">
    <div className="sp-agent-art" aria-hidden="true">
      <BotMotion className="sp-agent-bot" role="documents" action={action} paused={action === 'rest' || reduced || paused} />
    </div>
    <div role="status" aria-atomic="true">
      <div className="sp-agent-heading">
        <h3>Documents agent</h3>
        <span>{status}</span>
      </div>
      {stage === 'off' && <p>AI extraction is off. Enter fields manually from the original.</p>}
      {stage === 'idle' && <p>The agent runs only when you choose <strong>Extract fields</strong>. Manual entry skips AI.</p>}
      {stage === 'pending' && <p>{extractionTask}</p>}
      {result && <p>
        {count ? count + (count === 1 ? ' suggestion' : ' suggestions') : 'No suggestions'} returned
        {result.uncertain_fields.length > 0 && <> · {result.uncertain_fields.length} flagged as uncertain</>}
      </p>}
      {action !== 'rest' && <div className="sp-agent-call">
        <code>extract_document</code> · Profile v{documentProfileVersion}
        {result && <span>Tool used · <code>read_document</code></span>}
      </div>}
    </div>
    {action === 'work' && !reduced && <button className="sp-icon" type="button"
      aria-label={motionLabel} title={motionLabel} onClick={() => setPaused(value => !value)}>
      <Icon name={paused ? 'play' : 'pause'} />
    </button>}
  </section>;
}

function Dialog({ title, children, close, busy, error, stage }: {
  title: string; children: ReactNode; close: () => void; busy: string; error: string; stage?: DocumentStage;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const extracting = stage === 'pending';
  // Close while the dialog is still attached so the browser restores the opener.
  useLayoutEffect(() => {
    const dialog = ref.current!;
    const opener = document.activeElement;
    const fallback = dialog.closest('.sp')?.querySelector<HTMLButtonElement>('.sp-top .sp-primary');
    dialog.showModal();
    return () => {
      dialog.close();
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
      else fallback?.focus();
    };
  }, []);
  useEffect(() => {
    ref.current?.querySelector('.sp-scroll')?.scrollTo(0, 0);
    ref.current?.querySelector<HTMLElement>('h2')?.focus();
  }, [title, extracting]);
  return <dialog ref={ref} aria-labelledby="sp-heading" onCancel={e => { e.preventDefault(); if (!busy) close(); }}>
    <div className="sp-heading"><h2 id="sp-heading" tabIndex={-1}>{title}</h2>
      <button type="button" className="sp-icon" aria-label="Close" disabled={!!busy} onClick={close}><Icon name="close" /></button>
    </div>
    <div className="sp-scroll">
      {stage && <DocumentsAgent stage={stage} />}
      <fieldset disabled={!!busy}>{children}</fieldset>
    </div>
    {(error || (busy && !extracting)) && <div className={error ? 'sp-alert' : 'sp-notice'} role={error ? 'alert' : 'status'}>{error || busy}</div>}
  </dialog>;
}

export function DeliveryFields({ value, change, requireLocal }: {
  value: Edit; change: (patch: Partial<Edit>) => void; requireLocal: boolean;
}) {
  const id = useId();
  return <section className="sp-delivery" aria-labelledby={id}>
    <h3 id={id}><Icon name="pin" />Where do you ship from?</h3>
    <p>Use place names only. Give total days from order to arrival for each route.</p>
    <div className="sp-grid">
      {(['origin_city', 'origin_state', 'origin_country'] as const).map(key =>
        <label key={key}>{deliveryLabels[key]}<input value={value[key]} autoComplete="off"
          onChange={e => change({ [key]: e.target.value })} /></label>)}
      <label>Local lead time (days)<input inputMode="numeric" required={requireLocal}
        placeholder={requireLocal ? 'Days' : 'Unknown'} value={value.lead_days}
        onChange={e => change({ lead_days: e.target.value })} /></label>
    </div>
    {(['interstate', 'international'] as const).map(route => {
      const days = `${route}_days` as const;
      const enabled = value[route] === 'yes';
      const selected = enabled || value[route] === 'no' ? value[route] : '';
      return <fieldset className="sp-route" key={route}>
        <legend>{route === 'interstate' ? 'Do you deliver to other states or provinces?' : 'Do you ship to other countries?'}</legend>
        <div className="sp-choices">
          {['', 'yes', 'no'].map(answer =>
            <label key={answer}><input type="radio" name={id + route} value={answer} checked={selected === answer}
              onChange={() => change({ [route]: answer })} />
              <span>{answer ? label(answer) : 'Unknown'}</span>
            </label>)}
        </div>
        {enabled && <div className="sp-grid">
          {route === 'international' && <label className="sp-wide">Which countries?
            <input required value={value.export_countries} aria-describedby={id + '-exports'} placeholder="Nepal, Bhutan"
              onChange={e => change({ export_countries: e.target.value })} />
            <small id={id + '-exports'}>Separate countries with commas or enter “all” for worldwide delivery.</small>
          </label>}
          <label className="sp-days">{deliveryLabels[days]} (days)
            <input required inputMode="numeric" placeholder="Days" value={value[days]}
              onChange={e => change({ [days]: e.target.value })} />
          </label>
        </div>}
      </fieldset>;
    })}
  </section>;
}

export function DeliverySummary({ product, compact = false }: { product: Offer | Draft; compact?: boolean }) {
  const info = deliveryDetails(product);
  if (compact) return <details className="sp-shipping">
    <summary><Icon name="pin" />Delivery · {info['Ships from'] === 'Unknown' ? 'Origin unknown' : info['Ships from']}</summary>
    <small>Local · {info['Local lead time']}</small>
    <small>Interstate · {info.Interstate}</small>
    <small>International · {info.International}</small>
    {info.Destinations && <small>Destinations · {info.Destinations}</small>}
  </details>;
  return <section className="sp-delivery sp-delivery-review">
    <h3><Icon name="globe" />Delivery</h3>
    <dl>{Object.entries(info).map(([key, text]) =>
      <div key={key}><dt>{key}</dt><dd>{text}</dd></div>)}</dl>
  </section>;
}

function ProductForm({ value, change: set, files, stock, submit, cancel, assistant }: {
  value: Edit; change: (patch: Partial<Edit>) => void; files: Evidence[]; stock: boolean;
  submit: () => void; cancel: () => void;
  assistant?: {
    session: Session; supplierId: string; listing: Listing; busy: boolean;
    onDraft: (event: SupplierDraftEvent) => void; onRestart: () => void;
  };
}) {
  const [active, setActive] = useState(false);
  const snapshot = assistant?.listing.snapshot;
  const gaps = listingGaps(value);
  const question = deliveryQuestion(value);
  const manual = Object.keys(assistant?.listing.manual ?? {}) as ListingField[];
  const keys = profiles[value.profile_id];
  const custom = value.rows.filter(row => !keys.includes(row.key) || row.custom);
  const standard = value.rows.filter(row => keys.includes(row.key) && !row.custom);
  const published = files.filter(file => file.status === 'published');
  const unavailable = value.evidence_ids.filter(id => !published.some(file => file.file_id === id));
  const { quantity, unit, evidence_ids } = value;

  return <div className={assistant ? 'sp-listing' : undefined}>
    {assistant && <aside className="sp-assistant">
      <SupplierVoice session={assistant.session} onDraft={assistant.onDraft}
        onActive={started => {
          setActive(started);
          if (started && snapshot) assistant.onRestart();
        }} disabled={assistant.busy} />
      <div className="sp-fill" role="status">
        <strong>Supplier ID · {assistant.supplierId}</strong>
        {snapshot && <>
          {!manual.length && !assistant.listing.baseline ?
            <p className="sp-question"><Icon name="pin" />{snapshot.summary}</p> :
            gaps.length ? <p>Still needed · {gaps.map(key => listingLabels[key]).join(', ')}</p> :
            question ? <p className="sp-question"><Icon name="pin" />{question}</p> : <p>Ready for your review</p>}
          {snapshot.fields.expires_on && !assistant.listing.manual.expires_at &&
            <p>Expiry uses the end of the day in your local time.</p>}
        </>}
        {!!manual.length && <p>Keeping your edits · {manual.map(key => listingLabels[key]).join(', ')}</p>}
      </div>
    </aside>}
    <form onSubmit={e => { e.preventDefault(); submit(); }}
      onKeyDown={e => { if (assistant && e.key === 'Enter' && e.target instanceof HTMLInputElement) e.preventDefault(); }}>
    <div className="sp-body">
      {stock ? <div><h3>{value.product_name}</h3><p>{value.supplier_name} · {value.currency} {value.price} per {unit}</p></div> :
        <div className="sp-grid">
          <label className="sp-wide">Product name<input required value={value.product_name}
            onChange={e => set({ product_name: e.target.value })} /></label>
          <label>Supplier name<input required value={value.supplier_name}
            onChange={e => set({ supplier_name: e.target.value })} /></label>
          <label>Business profile<select value={value.profile_id}
            onChange={e => set({ profile_id: e.target.value as Profile })}>
            {Object.keys(profiles).map(key => <option key={key} value={key}>{label(key)} v1</option>)}
          </select></label>
        </div>}
      <div className="sp-grid">
        <label>Available stock<input inputMode="decimal" required value={quantity}
          onChange={e => set({ quantity: e.target.value })} /></label>
        <label>Unit<input required value={unit} readOnly={stock} onChange={e => set({ unit: e.target.value })} /></label>
        {!stock && <>
          <label>Price per unit<input inputMode="decimal" required value={value.price}
            onChange={e => set({ price: e.target.value })} /></label>
          <label>Currency<input required maxLength={3} value={value.currency}
            onChange={e => set({ currency: e.target.value.toUpperCase() })} /></label>
        </>}
      </div>
      {!stock && <DeliveryFields value={value} change={set} requireLocal={!!snapshot && !assistant?.listing.baseline} />}
      <div className="sp-section">
        <h3>Stock dates</h3>
        <p>Local time · {Intl.DateTimeFormat().resolvedOptions().timeZone}. Leave unknown dates blank.</p>
        <div className="sp-grid">
          <label>Observed at<input type="datetime-local" step="1" value={value.observed_at}
            onChange={e => set({ observed_at: e.target.value })} /></label>
          <label>Expires at<input type="datetime-local" step="1" value={value.expires_at}
            onChange={e => set({ expires_at: e.target.value })} /></label>
        </div>
        <button type="button" className="sp-link" onClick={() => set({ observed_at: localTime(new Date().toISOString()) })}>
          Use current observation time</button>
      </div>
      {!stock && <>
        <div className="sp-section">
          <h3>{label(value.profile_id)} attributes</h3>
          <div className="sp-grid">
            {keys.map(key => {
              const text = standard.find(row => row.key === key)?.value ?? '';
              return <label key={key}>{label(key)}
                <textarea aria-label={label(key)} rows={text.includes('\n') ? 3 : 1} value={text}
                  onChange={e => set({ rows: [...value.rows.filter(row => row.key !== key || row.custom),
                    { key, value: e.target.value }] })} />
              </label>;
            })}
          </div>
          <FieldsEditor rows={custom} onChange={rows => set({ rows: [...standard, ...rows.map(row => ({ ...row, custom: true }))] })} />
        </div>
        <div className="sp-section"><h3>Certificates &amp; evidence</h3>
          {published.length === 0 && <p>Publish a document in Evidence, then edit this product to link it.</p>}
          {published.map(file => <label className="sp-check" key={file.file_id}>
            <input type="checkbox" checked={evidence_ids.includes(file.file_id)}
              onChange={e => set({ evidence_ids: e.target.checked ? [...evidence_ids, file.file_id] :
                evidence_ids.filter(id => id !== file.file_id) })} />
            <span>{file.name}<small>{label(file.scope)} · {file.reference}</small></span>
          </label>)}
          {unavailable.map(id => <label className="sp-check" key={id}>
            <input type="checkbox" checked onChange={() => set({ evidence_ids: evidence_ids.filter(key => key !== id) })} />
            Linked document unavailable · {id}
          </label>)}
        </div>
      </>}
    </div>
    <div className="sp-footer">
      {active && <span className="sp-review-state">Review ends the conversation.</span>}
      <button type="button" onClick={cancel}>Cancel</button>
      <button className="sp-primary">Review draft</button></div>
    </form>
  </div>;
}

function Details({ fields }: { fields: Fields }) {
  return <dl>{Object.entries(fields).map(([key, value]) =>
    <div key={key}><dt>{label(key)}</dt><dd>{value}</dd></div>)}</dl>;
}

export function MarketplaceReview({ offer, workspace, confirm, close, busy, error }: {
  offer: Offer; workspace: string; confirm: () => void; close: () => void; busy: string; error: string;
}) {
  const hiding = offer.marketplace === true;
  return <div className="sp-market-review">
    <div className="sp-body">
      {hiding ? <>
        <div>
          <h3>{offer.product_name}</h3>
          <p>{offer.supplier_name} · {workspace}</p>
        </div>
        <p>Buyers outside this workspace will no longer find this offer in marketplace searches.
          It stays published in {workspace}.</p>
        <p>Future edits stay private to this workspace until you list the offer again.</p>
      </> : <>
        <p>Signed-in, verified buyers worldwide can find this offer without joining your workspace ({workspace}).</p>
        <p><strong>Future edits stay listed.</strong> Published price and stock changes update the listing.
          Choose Hide from marketplace to withdraw it.</p>
        <div className="sp-market-summary">
          <strong>What buyers can see</strong>
          <Details fields={marketplaceDetails(offer)} />
          <p>Listed offers share the dispatch location, coverage and delivery times. Other attributes and documents stay private.
            Check the details above for sensitive information.</p>
        </div>
        {(Number(offer.quantity) === 0 || (offer.expires_at && Date.parse(offer.expires_at) <= Date.now())) &&
          <p className="sp-warning">This offer is expired or out of stock. It can appear in searches once you update it.</p>}
      </>}
    </div>
    <div className="sp-footer">
      {error ? <button className="sp-primary" onClick={close}>Refresh catalogue</button> : <>
        <button onClick={close}>Cancel</button>
        <button className="sp-primary" data-testid="marketplace-confirm" onClick={confirm}>
          {busy || (hiding ? 'Confirm hiding' : 'Confirm listing')}
        </button>
      </>}
    </div>
  </div>;
}

function ReviewProduct({ draft, original, files, back, publish }: {
  draft: Draft; original?: Offer; files: Evidence[]; back: () => void; publish: () => void;
}) {
  const attributes = otherAttributes(draft.attributes);
  const changed = draft.evidence_ids.filter(id => original?.evidence_ids.includes(id) &&
    original.evidence_revisions?.[id] !== draft.evidence_revisions[id]);
  return <>
    <div className="sp-body">
      <div><span className="sp-badge sp-pending">Unpublished draft</span><h3>{draft.product_name}</h3>
        <p>{draft.supplier_name} · {draft.supplier_id} · {label(draft.profile_id)} v1</p></div>
      <div className="sp-visibility-note">
        <Icon name={original?.marketplace ? 'globe' : 'lock'} />
        <p>{original?.marketplace
          ? 'This offer stays listed on the global marketplace. Verified buyers can see updated price, stock, dispatch location and delivery details.'
          : 'Publishing shares this offer only within your workspace. You can list it on the marketplace separately after publication.'}</p>
      </div>
      <Details fields={{
        Stock: (original ? stockText(original) + ' → ' : '') + stockText(draft),
        Price: money(draft) + ' per ' + draft.unit,
        'Observed at': stamp(draft.observed_at), 'Expires at': stamp(draft.expires_at),
        Evidence: draft.evidence_ids.map(id => {
          const file = files.find(f => f.file_id === id);
          const title = file ? file.name + ' · ' + label(file.scope) + ' · ' + file.reference : id;
          const previous = changed.includes(id) ? (original?.evidence_revisions?.[id] ?? 'Unknown') + ' → ' : '';
          return title + '\nRevision · ' + previous + draft.evidence_revisions[id];
        }).join('\n') || 'None linked',
      }} />
      <DeliverySummary product={draft} />
      {!!changed.length && <div className="sp-alert">Evidence changed. Publishing will link the updated
        revisions shown above, even if you only edited stock.</div>}
      {changed.map(id => {
        const file = files.find(f => f.file_id === id);
        return file && file.source_revision === draft.evidence_revisions[id] && <details key={id}>
          <summary>Review updated fields · {file.name}</summary>
          <Details fields={file.fields} />
        </details>;
      })}
      {!!draft.invalid_evidence_ids?.length && <div className="sp-alert">
        Check evidence. This offer will be excluded from buyer searches.
        Review the scope, reference and dates or unlink these documents before publishing.
        <ul>{draft.invalid_evidence_ids.map(id => <li key={id}>{files.find(file => file.file_id === id)?.name ?? id}</li>)}</ul>
      </div>}
      {Object.keys(attributes).length > 0 && <Details fields={attributes} />}
      {original && <div><small>Current revision · {original.source_revision}</small>
        <p>Publishing replaces the current offer. Buyers will need to recheck results that used this revision.</p></div>}
    </div>
    <div className="sp-footer"><button onClick={back}>Back to edit</button>
      <button className="sp-primary" onClick={publish}>Publish offer</button></div>
  </>;
}

function UploadForm({ submit }: { submit: (form: FormData) => void }) {
  return <form onSubmit={e => { e.preventDefault(); submit(new FormData(e.currentTarget)); }}>
    <div className="sp-body">
      <label>Original document<input type="file" name="file" required accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" /></label>
      <p>Up to 5 MB. Use an unlocked PDF of up to 5 pages, or a JPG or PNG up to 20 MP.</p>
      <label>Applies to<select name="scope">
        <option value="company">Company</option><option value="product">Product</option><option value="batch">Batch</option>
      </select></label>
      <label>Reference<input name="reference" required placeholder="Company, product or batch identifier" /></label>
    </div>
    <div className="sp-footer"><button className="sp-primary"><Icon name="upload" />Upload document</button></div>
  </form>;
}

function DocumentInfo({ file, save }: { file: Evidence; save: () => void }) {
  return <div>
    <h3>{file.name}</h3>
    <p>{label(file.scope)} · {file.reference}</p>
    <small>Revision · {file.source_revision}</small>
    <button className="sp-link" type="button" onClick={save}><Icon name="download" />Download original</button>
  </div>;
}

function ReviewEvidence({ file, extraction, manual, save, submit }: {
  file: Evidence; extraction: Extraction; manual: boolean; save: () => void; submit: (rows: Pair[]) => void;
}) {
  const [rows, setRows] = useState<Pair[]>(() => {
    const suggested = extraction.suggested_fields;
    const names = new Set([...Object.keys(suggested), ...extraction.uncertain_fields, ...Object.keys(file.fields)]);
    if (!names.size) ['issuer', 'certificate_id', 'covered_product', 'issued_on', 'expires_on'].forEach(key => names.add(key));
    return [...names].map(key => {
      const value = Object.hasOwn(suggested, key) ? suggested[key] : undefined;
      return {
        key, source: !manual && (value !== undefined || extraction.uncertain_fields.includes(key)) ? key : undefined,
        value: value == null ? (Object.hasOwn(file.fields, key) ? file.fields[key] : '') :
          typeof value === 'object' ? JSON.stringify(value) : String(value),
      };
    });
  });
  const [reviewed, setReviewed] = useState(false);
  return <form onSubmit={e => { e.preventDefault(); if (reviewed) submit(rows); }}>
    <div className="sp-body">
      <DocumentInfo file={file} save={save} />
      <div className="sp-section">
        <h3>{manual ? 'Manual entry' : 'Review document fields'}</h3>
        <p>Check each value against the original. Leave unknown values blank. Publication confirms your review only. It does not verify authenticity.</p>
        <p>For buyer searches, add a field such as <strong>type</strong> or <strong>standard</strong> if the document states it. Filenames don’t count as evidence.</p>
        <FieldsEditor rows={rows} extraction={extraction} onChange={next => { setRows(next); setReviewed(false); }} />
      </div>
      <label className="sp-check"><input type="checkbox" required checked={reviewed} onChange={e => setReviewed(e.target.checked)} />
        I reviewed these fields against the original document.</label>
    </div>
    <div className="sp-footer">
      <span className="sp-review-state" role="status">{reviewed ? 'Review confirmed' : 'Review required'}</span>
      <button className="sp-primary" disabled={!reviewed}>Publish evidence</button>
    </div>
  </form>;
}


function ImportList({ rows, load, open }: {
  rows: ImportRow[]; load: (file: File) => void; open: (row: ImportRow) => void;
}) {
  return <div className="sp-body">
    <p>Import new products only. Use prices per unit in major currency units, for example 42.50.
      Blank unit, currency and profile default to piece, INR and general.</p>
    <div><a className="sp-link" download="catalogue-template.csv"
      href={'data:text/csv;charset=utf-8,' + encodeURIComponent(columns.join(',') + '\r\n')}>
      <Icon name="download" />Download template</a>
      <small>Use attribute.color or another attribute.* column for extra fields.</small>
    </div>
    <label>CSV file<input type="file" accept=".csv,text/csv" onChange={e => {
      const file = e.target.files?.[0];
      if (file) load(file);
      e.target.value = '';
    }} /></label>
    {!!rows.length && <div>
      <h3>{rows.filter(row => !row.issue && !row.published && !row.unconfirmed).length} ready · {rows.filter(row => row.published).length} published</h3>
      <p>Review and publish one row at a time. Closing this window or choosing a new file clears this list.</p>
      {rows.map(({ row, edit, issue, published, unconfirmed }, i) => <div key={row} className="sp-line">
        <div><strong>{row}. {edit.product_name || 'Missing name'}</strong>
          <small>{edit.supplier_name} · {edit.quantity} {edit.unit} · {edit.currency} {edit.price}</small>
          {issue && !published && <small className="sp-warning">{issue}</small>}
          {unconfirmed && !published && <small className="sp-warning">Publication unconfirmed. Review this row to retry safely.</small>}</div>
        {published ? <span className="sp-badge">Published</span> :
          <button onClick={() => open(rows[i])}>{issue ? 'Correct' : 'Review'}</button>}
      </div>)}
    </div>}
  </div>;
}

type Editing = { value: Edit; original?: Offer; stock?: boolean; batch?: ImportRow[]; row?: number; listing?: Listing };
type Panel =
  | { kind: 'marketplace'; offer: Offer }
  | { kind: 'import'; rows: ImportRow[] }
  | ({ kind: 'edit' } & Editing)
  | ({ kind: 'review'; draft: Draft; retry: Awaited<ReturnType<typeof retryIdentity>> } & Editing)
  | { kind: 'upload' }
  | { kind: 'document'; file: Evidence }
  | { kind: 'fields'; file: Evidence; extraction: Extraction; manual: boolean };

function ProductTable({ offers, files, edit, marketplace }: {
  offers: Offer[]; files: Evidence[]; edit: (offer: Offer, stock: boolean) => void;
  marketplace: (offer: Offer) => void;
}) {
  const evidence = new Map(files.map(f => [f.file_id, f]));
  const [, tick] = useState(0);
  const now = Date.now();
  const nextExpiry = offers.reduce((next, p) => {
    const expires = p.expires_at ? Date.parse(p.expires_at) : 0;
    return expires > now ? Math.min(next, expires) : next;
  }, Infinity);
  useEffect(() => {
    if (!Number.isFinite(nextExpiry)) return;
    const update = () => tick(value => value + 1);
    const timer = window.setTimeout(update, Math.min(2_147_483_647, nextExpiry - Date.now()));
    document.addEventListener('visibilitychange', update);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', update);
    };
  }, [nextExpiry, now]);
  return <table aria-label="Published offers">
    <thead><tr><th>Product</th><th>Available stock</th><th>Unit price</th><th>Evidence</th><th>Visibility</th><th>Actions</th></tr></thead>
    <tbody>{offers.map(p => <tr key={p.offer_id}>
      <th scope="row"><strong>{p.product_name}</strong><small>{label(p.profile_id)} v1 · {p.supplier_name}</small>
        <small>Published · {stamp(p.published_at)}</small>
        <DeliverySummary product={p} compact /></th>
      <td data-label="Stock"><strong>{stockText(p)}</strong><small>Observed · {stamp(p.observed_at)}</small>
        {p.expires_at && <small className={Date.parse(p.expires_at) <= now ? 'sp-warning' : ''}>
          {Date.parse(p.expires_at) <= now ? 'Expired' : 'Expires'} · {stamp(p.expires_at)}</small>}
      </td>
      <td data-label="Unit price">{money(p)}<small>per {p.unit}</small></td>
      <td data-label="Evidence"><span>{p.evidence_ids.length ? p.evidence_ids.length + ' linked' : 'None'}</span>
        {evidenceChanged(p, evidence) ?
          <small className="sp-warning">Evidence changed. Review and republish to restore buyer visibility.</small> :
          !!p.invalid_evidence_ids?.length && <small className="sp-warning">Check evidence. Edit the links to restore buyer visibility.</small>}
      </td>
      <td className="sp-market-cell">
        <div className="sp-market">
          <span className={'sp-visibility' + (p.marketplace ? ' sp-listed' : '')} data-testid="marketplace-status">
            <Icon name={p.marketplace ? 'globe' : 'lock'} />{p.marketplace ? 'Listed on marketplace' : 'Workspace only'}
          </span>
          <button className="sp-link" data-testid="marketplace-action" onClick={() => marketplace(p)}>
            {p.marketplace ? 'Hide from marketplace' : 'List on marketplace'}
          </button>
        </div>
      </td>
      <td><div className="sp-actions"><button onClick={() => edit(p, true)}>Update stock</button>
        <button className="sp-link" onClick={() => edit(p, false)}><Icon name="edit" />Edit</button></div></td>
    </tr>)}</tbody>
  </table>;
}

function EvidenceTable({ files, open }: { files: Evidence[]; open: (file: Evidence) => void }) {
  return <table aria-label="Evidence documents">
    <thead><tr><th>Document</th><th>Applies to</th><th>Reference</th><th>Status</th><th>Actions</th></tr></thead>
    <tbody>{files.map(file => <tr key={file.file_id}>
      <th scope="row"><span className="sp-filename"><Icon name="file" />{file.name}</span></th>
      <td data-label="Applies to">{label(file.scope)}</td>
      <td data-label="Reference">{file.reference}</td>
      <td data-label="Status">{file.status === 'published' ? <span className="sp-badge">Published</span> :
        <span className="sp-badge sp-pending">Uploaded</span>}</td>
      <td><button onClick={() => open(file)}>{file.status === 'published' ? 'View details' : 'Review document'}</button></td>
    </tr>)}</tbody>
  </table>;
}

export default function Supplier({ session }: { session: Session }) {
  if (!session.roles.includes('supplier') || !session.supplier_ids.length)
    return <div className="sp"><h1>Supplier catalogue</h1><p>Ask a workspace administrator to assign a supplier to your account.</p></div>;
  return <SupplierWorkspace key={JSON.stringify([session.workspace_id, session.uid, session.supplier_ids])} session={session} />;
}

function SupplierWorkspace({ session }: { session: Session }) {
  const [supplierId, select] = useState(session.supplier_ids[0]);
  return <Catalogue key={supplierId} session={session} supplierId={supplierId} select={select} />;
}

function Catalogue({ session, supplierId, select }: {
  session: Session; supplierId: string; select: (id: string) => void;
}) {
  const [offers, setOffers] = useState<Offer[]>([]);
  const [files, setFiles] = useState<Evidence[]>([]);
  const [loading, setLoading] = useState(true);
  const [refresh, reload] = useState(0);
  const [loadError, setLoadError] = useState('');
  const [documents, showDocuments] = useState(false);
  const [query, search] = useState('');
  const [filter, setFilter] = useState('');
  const [panel, setPanel] = useState<Panel | null>(null);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const name = offers[0]?.supplier_name ?? '';

  useEffect(() => {
    let active = true;
    setLoading(true);
    setLoadError('');
    Promise.all([api<Offer[]>(session, '/catalogue'), api<Evidence[]>(session, '/files')])
      .then(([products, evidence]) => {
        if (!active) return;
        setOffers(products.filter(p => p.supplier_id === supplierId)
          .sort((a, b) => Date.parse(b.published_at) - Date.parse(a.published_at)));
        setFiles(evidence.filter(f => f.supplier_id === supplierId));
      }).catch(err => {
        if (active) { setLoadError(message(err)); setOffers([]); setFiles([]); }
      }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [session, supplierId, refresh]);

  function switchView(tab: boolean) {
    showDocuments(tab); search(''); setFilter(''); setNotice('');
  }
  function refreshCatalogue() {
    setLoading(true);
    setNotice('');
    reload(n => n + 1);
  }
  function open(next: Panel | null) {
    setPanel(next); setError(''); setNotice('');
  }
  function close() {
    // A lost response may mean the change took effect. Discard the old
    // revision and reload before allowing a new visibility decision.
    if (panel?.kind === 'marketplace' && error) refreshCatalogue();
    if (panel && (panel.kind === 'edit' || panel.kind === 'review') && panel.batch)
      open({ kind: 'import', rows: panel.batch });
    else open(null);
  }
  async function run(task: string, action: () => Promise<void>) {
    if (busy) return;
    setBusy(task);
    setError('');
    try { await action(); }
    catch (err) { setError(message(err)); }
    finally { setBusy(''); }
  }
  function saveDraft(edit: Editing) {
    return run('Saving draft…', async () => {
      const body = { ...productInput(edit.value, supplierId, edit.original), offer_id: edit.original?.offer_id };
      const retry = await retryIdentity(session, 'offer', [body, edit.original?.source_revision, edit.row], edit.value.publishKey);
      const draft = await api<Draft>(session, '/catalogue', { ...body, idempotency_key: retry.draftKey });
      if (draft.supplier_id !== supplierId || (edit.original && draft.offer_id !== edit.original.offer_id))
        throw Error('Draft does not match the selected offer.');
      if (draft.evidence_ids.some(id => !draft.evidence_revisions?.[id]))
        throw Error('Missing evidence revisions. Close this window and refresh the catalogue.');
      // A second reviewer may have corrected the document since this tab loaded.
      if (evidenceChanged(draft, new Map(files.map(f => [f.file_id, f])))) {
        const latest = await api<Evidence[]>(session, '/files');
        setFiles(latest.filter(f => f.supplier_id === supplierId));
      }
      open({ ...edit, value: { ...edit.value, publishKey: retry.key }, kind: 'review', draft, retry });
    });
  }
  function publish({ draft, original, batch, row, value, retry }: Extract<Panel, { kind: 'review' }>) {
    return run('Publishing offer…', async () => {
      const result = await submitWrite(retry, () => api<Offer>(session, '/catalogue/' + encodeURIComponent(draft.offer_id) + '/publish', {
        draft_id: draft.draft_id, expected_revision: original?.source_revision ?? null, idempotency_key: retry.key,
      }), () => {
        if (batch) setPanel(prev => prev?.kind === 'review' ? { ...prev,
          batch: batch.map(r => r.row === row ? { ...r, edit: value, issue: '', unconfirmed: true } : r),
        } : prev);
      });
      if (result.supplier_id !== supplierId || result.offer_id !== draft.offer_id) throw Error('Unexpected offer. Refresh to check publication.');
      setOffers(prev => [result, ...prev.filter(p => p.offer_id !== result.offer_id)]);
      open(batch ? { kind: 'import', rows: batch.map(r => r.row === row ? { ...r, edit: value, published: true } : r) } : null);
      switchView(false);
      setNotice(result.product_name + ' published with ' + stockText(result) + ' available. ' +
        (result.marketplace ? 'The marketplace listing has been updated.' : 'Visible only in this workspace.'));
    });
  }
  function updateVisibility(offer: Offer) {
    return run(offer.marketplace ? 'Hiding listing…' : 'Listing offer…', async () => {
      const path = '/catalogue/' + encodeURIComponent(offer.offer_id) + '/marketplace';
      const updated = await changeMarketplace(offer, body => api<Offer>(session, path, body, 'PUT'));
      setOffers(previous => previous.map(item => item.offer_id === updated.offer_id ? updated : item));
      open(null);
      setNotice(updated.product_name + (updated.marketplace
        ? ' is listed on the global marketplace. Future published edits will update the listing.'
        : ' is hidden from the marketplace and stays published in this workspace.'));
    });
  }
  function recordFile(file: Evidence) {
    if (file.supplier_id !== supplierId) throw Error('This document is unavailable for the selected supplier.');
    setFiles(prev => [file, ...prev.filter(f => f.file_id !== file.file_id)]);
    switchView(true);
  }
  function upload(data: FormData) {
    return run('Uploading document…', async () => {
      const original = data.get('file');
      if (!(original instanceof File) || !original.size || original.size > 5 * 1024 * 1024)
        throw Error('Choose a nonempty document up to 5 MB.');
      data.set('supplier_id', supplierId);
      const retry = await retryIdentity(session, 'upload', [supplierId, data.get('scope'),
        String(data.get('reference')).trim(), original.name, original.type, await digest(await original.arrayBuffer())]);
      data.set('idempotency_key', retry.key);
      const file = await submitWrite(retry, () => api<Evidence>(session, '/files', data));
      recordFile(file);
      open({ kind: 'document', file });
    });
  }
  function extract(file: Evidence, manual: boolean) {
    return run(manual ? 'Preparing manual entry…' : extractionTask, async () => {
      const extraction = await api<Extraction>(session, '/extractions', {
        file_id: file.file_id, profile_version: documentProfileVersion, manual,
      });
      if (file.file_id !== extraction.file_id || file.source_revision !== extraction.source_revision)
        throw Error('The document changed. Close this window and refresh before reviewing it.');
      open({ kind: 'fields', file, extraction, manual });
    });
  }
  function confirmFields(extraction: Extraction, rows: Pair[]) {
    return run('Publishing evidence…', async () => {
      const fields = toFields(rows);
      if (!Object.keys(fields).length) throw Error('Enter at least one field from the original.');
      const file = await api<Evidence>(session, '/extractions/' + encodeURIComponent(extraction.extraction_id) + '/publish', {
        expected_revision: extraction.source_revision, fields, reviewed: true, idempotency_key: extraction.extraction_id,
      });
      recordFile(file);
      open(null);
      const affected = offers.filter(p => p.evidence_ids.includes(file.file_id)).length;
      setNotice(file.name + ' published. ' + (affected
        ? 'Evidence changed on ' + affected + (affected === 1 ? ' product.' : ' products.') + ' Review and republish affected offers in Products.'
        : 'Edit a product to link this document.'));
    });
  }
  function original(file: Evidence) {
    return run('Downloading original…', () => download(session, file.file_id, file.name));
  }


  function changeProduct(patch: Partial<Edit>) {
    setPanel(current => current?.kind === 'edit' ? {
      ...current, value: { ...current.value, ...patch },
      listing: current.listing && manualChanges(current.listing, patch),
    } : current);
  }

  function fillProduct(event: SupplierDraftEvent) {
    setPanel(current => {
      if (current?.kind !== 'edit' || !current.listing) return current;
      return {
        ...current, value: applyListing(current.value, current.listing.manual, event, current.listing.baseline),
        listing: { ...current.listing, snapshot: event },
      };
    });
  }

  function restartListing() {
    // Each new conversation emits complete snapshots from an empty session.
    setPanel(current => current?.kind === 'edit' && current.listing ? {
      ...current, listing: { manual: current.listing.manual, baseline: current.value },
    } : current);
  }

  function renderPanel(current: Panel): [string, ReactNode, DocumentStage?] {
    const standby = session.extraction ? 'idle' : 'off';
    switch (current.kind) {
      case 'marketplace':
        return [current.offer.marketplace ? 'Hide from marketplace?' : 'List on the global marketplace?',
          <MarketplaceReview offer={current.offer} workspace={session.workspace_name || session.workspace_id}
            confirm={() => updateVisibility(current.offer)} close={close} busy={busy} error={error} />];
      case 'edit':
        return [current.stock ? 'Update stock' : current.original ? 'Edit product' : current.row ? 'Review row ' + current.row : 'Add product',
          <ProductForm value={current.value} change={changeProduct}
            assistant={current.listing && { session, supplierId, listing: current.listing, busy: !!busy,
              onDraft: fillProduct, onRestart: restartListing }}
            stock={!!current.stock} files={files} submit={() => saveDraft(current)} cancel={close} />];
      case 'review':
        return ['Review offer', <ReviewProduct {...current} files={files} publish={() => publish(current)}
          back={() => open({ ...current, kind: 'edit', listing: current.listing && {
            manual: current.listing.manual, baseline: current.value,
          } })} />];
      case 'import':
        return ['Import CSV', <ImportList rows={current.rows} load={file => run('Reading CSV…', async () => {
          open({ kind: 'import', rows: [] });
          if (file.size > 2 * 1024 * 1024) throw Error('Choose a CSV up to 2 MB.');
          open({ kind: 'import', rows: parseCsv(await file.text(), supplierId, name) });
        })} open={({ row, edit }) => open({ kind: 'edit', value: edit, row, batch: current.rows })} />];
      case 'upload':
        return ['Upload evidence', <UploadForm submit={upload} />, standby];
      case 'document': {
        const { file } = current;
        return [file.status === 'published' ? 'Published evidence' : 'Review document', <>
          <div className="sp-body">
            <DocumentInfo file={file} save={() => original(file)} />
            {file.status === 'published' && <>
              <Details fields={file.fields} />
              <p>Supplier reviewed. Publishing corrections creates a new revision.</p>
            </>}
          </div>
          <div className="sp-footer">
            <button className={session.extraction ? '' : 'sp-primary'} onClick={() => extract(file, true)}>
              {file.status === 'published' ? 'Edit manually' : 'Enter manually'}</button>
            {session.extraction && <button className="sp-primary" onClick={() => extract(file, false)}>Extract fields</button>}
          </div>
        </>, busy === extractionTask ? 'pending' : standby];
      }
      case 'fields':
        return ['Review evidence', <ReviewEvidence {...current} save={() => original(current.file)}
          submit={rows => confirmFields(current.extraction, rows)} />, current.manual ? undefined : current.extraction];
    }
  }

  const term = query.trim().toLowerCase();
  const visibleOffers = offers.filter(p => (!filter || p.profile_id === filter) &&
    [p.product_name, p.supplier_name, p.unit, ...Object.values(p.attributes)].some(s => s.toLowerCase().includes(term)));
  const visibleFiles = files.filter(f => (!filter || f.status === filter) &&
    [f.name, f.reference, f.scope, ...Object.values(f.fields)].some(s => s.toLowerCase().includes(term)));
  const total = documents ? files.length : offers.length;
  const visible = documents ? visibleFiles.length : visibleOffers.length;
  const [title, content, stage] = panel ? renderPanel(panel) : ['', null];
  const add = () => open(documents ? { kind: 'upload' } : {
    kind: 'edit', value: startEdit(name), listing: session.voice ? { manual: {} } : undefined,
  });
  const action = documents ? 'Upload evidence' : 'Add product';
  const ready = !loading && !loadError;
  return <div className="sp">
    <div className="sp-top">
      <div><h1>Supplier catalogue</h1>
        <p>Workspace · {session.workspace_name || session.workspace_id}</p>
        {session.supplier_ids.length > 1 ? <label className="sp-supplier">Supplier
          <select value={supplierId} onChange={e => select(e.target.value)}>
            {session.supplier_ids.map(id => <option key={id} value={id}>{id}</option>)}
          </select></label> : <p>{name && name + ' · '}Supplier ID {supplierId}</p>}
      </div>
      <div className="sp-actions">
        {!documents && <button disabled={!ready} onClick={() => open({ kind: 'import', rows: [] })}><Icon name="upload" />Import CSV</button>}
        <button className="sp-primary" disabled={!ready} onClick={add}
          aria-describedby={!documents && session.voice ? 'sp-entry' : undefined}>
          <Icon name={documents ? 'upload' : 'add'} />{action}</button>
        {!documents && session.voice && <small id="sp-entry">Add a product by voice, text or form.</small>}
      </div>
    </div>
    <div className="sp-tabs" role="group" aria-label="Catalogue views">
      <button aria-pressed={!documents} onClick={() => switchView(false)}>Products {ready && <span>{offers.length}</span>}</button>
      <button aria-pressed={documents} onClick={() => switchView(true)}>Evidence {ready && <span>{files.length}</span>}</button>
    </div>
    {notice && <div role="status" className="sp-notice">{notice}</div>}
    <div className="sp-card" aria-busy={loading}>
      <div className="sp-tools">
        <div className="sp-search"><Icon name="search" />
          <input type="search" aria-label={documents ? 'Search documents' : 'Search products'}
            placeholder={documents ? 'Search documents or references' : 'Search products or attributes'}
            value={query} onChange={e => search(e.target.value)} /></div>
        <select aria-label={documents ? 'Filter by status' : 'Filter by business profile'} value={filter}
          onChange={e => setFilter(e.target.value)}>
          <option value="">{documents ? 'All statuses' : 'All profiles'}</option>
          {(documents ? ['uploaded', 'published'] : Object.keys(profiles)).map(key =>
            <option value={key} key={key}>{label(key)}</option>)}
        </select>
        <button className="sp-icon" aria-label="Refresh catalogue" title="Refresh catalogue" disabled={loading}
          onClick={refreshCatalogue}><Icon name="refresh" /></button>
      </div>
      {loading ? <div role="status" className="sp-empty">Loading catalogue…</div> :
        loadError ? <div role="alert" className="sp-empty"><h3>Catalogue unavailable</h3><p>{loadError}</p>
          <button onClick={refreshCatalogue}>Try again</button></div> :
        !visible ? <div className="sp-empty">
          <div className="sp-symbol"><Icon name={total ? 'search' : documents ? 'file' : 'box'} /></div>
          <h3>{total ? 'No matches' : documents ? 'No evidence uploaded' : 'No published products'}</h3>
          <p>{total ? 'Try a different search or clear the filters.' : documents ?
            'Upload a certificate, review its fields and publish it to link it to products.' :
            'Add your first product or import a CSV. Buyers see offers only after you publish them.'}</p>
          {total ? <button onClick={() => switchView(documents)}>Clear filters</button> :
            <button onClick={add}><Icon name={documents ? 'upload' : 'add'} />{documents ? 'Upload first document' : 'Add first product'}</button>}
        </div> : documents ?
          <EvidenceTable files={visibleFiles} open={file => open({ kind: 'document', file })} /> :
          <ProductTable offers={visibleOffers} files={files} marketplace={offer => open({ kind: 'marketplace', offer })} edit={(offer, stock) => {
            const value = startEdit(name, offer);
            open({ kind: 'edit', value, original: offer, stock,
              listing: !stock && session.voice ? { manual: {}, baseline: value } : undefined });
          }} />}
    </div>
    {panel && <Dialog title={title} busy={busy} error={error} close={close} stage={stage}>{content}</Dialog>}
  </div>;
}
