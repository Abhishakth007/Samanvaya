import { minorUnits } from './money';
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { api, download, events, type Session } from './api';
import Voice, { type BuyerBatchEvent, type CatalogueMatch, type ConversationEvent } from './Voice';
import BuyerBasket from './BuyerBasket';
import { requestEvidence, verifiedCertificate, verificationNotice } from './basketRequests';
import type { SpeechDraft } from './buyerSpeech';
import { activityUpdate, conversationUpdate, interruptSearch, matchesRequest, type DeskSearch } from './deskSearch';
import { amount, budgetInput, evidenceProblem, recoverEdit, type Brief, type Requirement } from './buyerRequest';
import './buyer.css';
import SwarmStage from './SwarmStage';
import { title, type ActivityEvent } from './swarm';

export type Offer = {
  offer_id: string;
  marketplace?: boolean;
  supplier_id: string;
  supplier_name: string;
  product_name: string;
  profile_id: string;
  quantity: string;
  unit: string;
  price_minor: number;
  currency: string;
  attributes: Record<string, string>;
  lead_days: number | null;
  delivery_route?: 'local' | 'interstate' | 'international' | 'unknown';
  delivery_status?: 'unconfirmed' | 'estimated' | 'unsupported';
  delivery_days?: number | null;
  source_revision: string;
  observed_at: string | null;
  received_at?: string | null;
  published_at: string;
  expires_at: string | null;
  evidence_ids: string[];
  evidence_revisions?: Record<string, string>;
};
export type Proposal = {
  request_id: string;
  requirement_version: number;
  run_id: string;
  public_summary: string;
  unresolved_fields: string[];
  candidate_offer_ids: string[];
  source_versions: Record<string, string>;
  offers: Offer[];
};
type Snapshot = { offer: Offer; requirement: Requirement };
export type Approval = Snapshot & { approval_id: string; payload_hash: string; expires_at: string };
export type Draft = Snapshot & {
  draft_id: string; created_at: string; stale: boolean; source_versions?: Record<string, string>;
};
type Evidence = {
  file_id: string;
  name: string;
  supplier_id: string;
  scope: string;
  reference: string;
  status: 'uploaded' | 'published';
  source_revision: string;
  fields: Record<string, string>;
  scan_status?: string;
  certificate_check?: { status: string } | null;
};

export function VerificationFilter({ checked, change }: { checked: boolean; change: (checked: boolean) => void }) {
  return <label style={{ display: 'flex', alignItems: 'center', gap: 8, paddingBlock: 8 }}>
    <input type="checkbox" checked={checked} onChange={e => change(e.target.checked)}
      style={{ width: 18, height: 18, minHeight: 18, margin: 0, padding: 0 }} />
    Require verified certification
  </label>;
}

const paths = {
  drafts: 'M5 3h10l4 4v14H5z M14 3v6h5 M9 13h6 M9 17h4',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  plus: 'M5 12h14M12 5v14',
  close: 'm6 6 12 12M6 18 18 6',
  check: 'm4 12 5 5L20 6',
  edit: 'M4 20l4-1L20 7l-3-3L5 16z M14 7l3 3',
  pause: 'M8 5v14M16 5v14',
  play: 'M7 4v16l12-8z',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0zm-2 5 6 6',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4',
  globe: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM3 12h18M12 3c5 5 5 13 0 18-5-5-5-13 0-18Z',
  workspace: 'M3 21h18M5 21V4h10v17m0-12h4v12M9 8h2m-2 4h2m-2 4h2',
  refresh: 'M20 10a8 8 0 1 0-1 7m1-13v6h-6',
};
function Icon({ name }: { name: keyof typeof paths }) {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={paths[name]} />
  </svg>;
}

function dateTime(value?: string | null) {
  if (!value || !Number.isFinite(Date.parse(value))) return 'Unknown';
  return new Date(value).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' });
}
function today() {
  return new Date().toISOString().slice(0, 10);
}
function quantityLabel(value: { quantity: string; unit: string }) {
  const { quantity, unit } = value;
  return quantity + ' ' + (unit === 'piece' && !/^0*1(\.0+)?$/.test(quantity) ? 'pieces' : unit);
}
function problem(error: unknown) {
  const status = (error as { status?: number })?.status;
  if (status === 401) return 'Your session expired. Sign in again to continue.';
  if (status === 403) return 'You don’t have access to this record.';
  if (status === 429) return 'Request limit reached. Try again later.';
  return error instanceof Error && error.message ? error.message : 'Connection interrupted. Please try again.';
}
function Notice({ children }: { children: ReactNode }) {
  return <div role="alert" className="by-notice">{children}</div>;
}

type FormSeed = Pick<Offer, 'product_name' | 'unit' | 'currency' | 'profile_id' | 'supplier_name' | 'marketplace'>
  | { draft: SpeechDraft; original: string };

function RequestForm({ previous, saving, onSubmit, onCancel, seed, conflict, keepEdits, onUnit }: {
  previous?: Requirement; saving: boolean; onSubmit: (brief: Brief) => void;
  onCancel: () => void; seed?: FormSeed; conflict?: boolean; keepEdits: () => void; onUnit: (unit: string) => void;
}) {
  const [query, setQuery] = useState(previous?.product_query ?? '');
  const [quantity, setQuantity] = useState(previous?.quantity ?? '');
  const [destination, setDestination] = useState(previous?.destination ?? '');
  const [deadline, setDeadline] = useState(previous?.deadline ?? '');
  const [verifiedOnly, setVerifiedOnly] = useState(previous?.required_evidence.includes(verifiedCertificate) ?? false);
  const [evidence, setEvidence] = useState(previous?.required_evidence.filter(item => item !== verifiedCertificate).join(', ') ?? '');
  const [transcript, setTranscript] = useState('');
  const [profile, setProfile] = useState(previous?.profile_id ?? 'general');
  const [unit, setUnit] = useState(previous?.unit ?? 'piece');
  const [currency, setCurrency] = useState(previous?.currency ?? 'INR');
  const [budget, setBudget] = useState(previous?.budget_minor == null ? '' : budgetInput(previous.budget_minor, previous.currency));
  const [clearedBudget, setClearedBudget] = useState(false);
  const [error, setError] = useState('');
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => onUnit(unit), [unit, onUnit]);
  useEffect(() => {
    if (!seed) return;
    if ('draft' in seed) {
      const { draft, original } = seed;
      setTranscript(original);
      setQuery(draft.product);
      if (draft.quantity.trim()) setQuantity(draft.quantity.trim());
      if (draft.unit.trim()) setUnit(draft.unit.trim());
      if (draft.destination.trim()) setDestination(draft.destination.trim());
      if (draft.deadline) setDeadline(draft.deadline);
    } else {
      setQuery(seed.product_name);
      setTranscript('');
      setUnit(seed.unit);
      setProfile(seed.profile_id);
      if (currency !== seed.currency && budget) {
        setBudget('');
        setClearedBudget(true);
      }
      setCurrency(seed.currency);
    }
    setError('');
    input.current?.focus();
  }, [seed]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (conflict) return;
    const values = new FormData(event.currentTarget);
    const read = (key: string) => String(values.get(key) ?? '').trim();
    const quantity = read('quantity');
    const budget = read('budget');
    if (!query.trim() || !unit.trim() || !read('destination')) {
      return setError('Enter a product, unit and delivery destination.');
    }
    if (query.trim().length > 500) return setError('Shorten the description to 500 characters or fewer.');
    if (!/^\d+(\.\d+)?$/.test(quantity) || !/[1-9]/.test(quantity)) {
      return setError('Enter a quantity above zero, such as 25 or 1.5.');
    }
    let minor = null;
    if (budget) {
      try {
        minor = minorUnits(budget, currency);
      } catch {
        return setError('Enter a positive budget using the decimal places allowed for ' + currency + '.');
      }
      if (!minor) return setError('Enter a positive budget or leave it blank.');
    }
    setError('');
    onSubmit({
      product_query: query.trim(), quantity, unit: unit.trim(), profile_id: profile, profile_version: 1,
      destination: read('destination'), deadline: read('deadline'), currency, budget_minor: minor,
      required_evidence: requestEvidence(read('evidence'), verifiedOnly),
    });
  }

  return <form className="by-panel by-form" onSubmit={submit} data-testid="buyer-request">
    <fieldset disabled={saving}>
      <div className="by-row">
        <h2>{previous ? 'Edit request' : 'New request'}</h2>
        <button className="by-link" type="button" onClick={onCancel}>Cancel</button>
      </div>
      {seed && !('draft' in seed) && <div className="by-seed">
        <OfferSource offer={seed} />
        <span>Started from {seed.supplier_name}. The search checks both sources.</span>
      </div>}
      <div className="by-query">
        <label htmlFor="by-query">What do you need?</label>
        <textarea ref={input} id="by-query" required maxLength={500} rows={3} name="product_query" data-testid="product-query"
          placeholder="Describe a product, like recycled cardboard boxes with reinforced corners"
          value={query} onChange={e => setQuery(e.target.value)} />
        {transcript && <details className="by-transcript">
          <summary>Original transcript</summary><p>{transcript}</p>
        </details>}
      </div>
      <div className="by-grid">
        <label>Quantity<input required maxLength={32} inputMode="decimal" name="quantity" placeholder="e.g. 500"
          value={quantity} onChange={e => setQuantity(e.target.value)} data-testid="quantity" /></label>
        <label>Unit<input required maxLength={40} name="unit" list="by-units" value={unit} onChange={e => setUnit(e.target.value)} /></label>
        <datalist id="by-units">{['piece', 'kg', 'g', 'm', 'litre', 'box', 'roll'].map(u => <option key={u}>{u}</option>)}</datalist>
        <label>Product profile<select name="profile_id" value={profile} onChange={e => setProfile(e.target.value)}>
          <option value="general">General</option><option value="textiles">Textiles</option><option value="food">Food</option>
        </select></label>
        <label>Deliver to<input required maxLength={300} name="destination" placeholder="City or address"
          value={destination} onChange={e => setDestination(e.target.value)} /></label>
        <label>Needed by <small>UTC</small><input required type="date" min={today()} name="deadline"
          value={deadline} onChange={e => setDeadline(e.target.value)} /></label>
        <div>
          <label htmlFor="by-budget">Total budget <small>Optional</small></label>
          <div className="by-money">
            <input id="by-budget" name="budget" inputMode="decimal" placeholder="Amount"
              value={budget} onChange={e => { setBudget(e.target.value); setClearedBudget(false); }} />
            <input aria-label="Currency" name="currency" required maxLength={3} pattern="[A-Z]{3}"
              title="Three-letter currency code" value={currency} onChange={e => setCurrency(e.target.value.toUpperCase())} />
          </div>
          {clearedBudget && <small role="status">Currency changed. Enter a new budget if needed.</small>}
        </div>
      </div>
      <div>
        <label htmlFor="by-evidence">Required evidence <small>Optional</small></label>
        <input id="by-evidence" aria-describedby="by-evidence-help" name="evidence" placeholder="e.g. Quality, ISO 9001" value={evidence}
          onChange={e => setEvidence(e.target.value)} />
        <p id="by-evidence-help">Each value must match a supplier-reviewed document type, title, standard,
          certification or certificate ID. Filenames alone don’t qualify. Separate up to 20 values with commas
          (160 characters each). Marketplace listings don’t share evidence documents.</p>
        <VerificationFilter checked={verifiedOnly} change={setVerifiedOnly} />
        {verifiedOnly && <p role="status">{verificationNotice}</p>}
      </div>
      {error && <Notice>{error}</Notice>}
      {conflict && previous && <Notice>
        <strong>Another edit was saved as v{previous.requirement_version}.</strong>
        <RequirementInfo value={previous} />
        <p>Your edits are still in the form. Compare them before updating the saved request.</p>
        <div className="by-buttons">
          <button type="button" className="by-link" onClick={onCancel}>Use saved request</button>
          <button type="button" className="by-link" onClick={keepEdits}>Keep editing my version</button>
        </div>
      </Notice>}
      <div className="by-row by-actions">
        <span>Nothing is sent to suppliers.</span>
        <button className="by-primary" data-testid="find-offers" disabled={saving || conflict}>
          {saving ? 'Saving…' : previous ? 'Update & search' : 'Find offers'}<Icon name="arrow" />
        </button>
      </div>
    </fieldset>
  </form>;
}

type Source = { marketplace?: boolean; offer_id?: string };
function isGlobal(offer: Source) {
  return offer.marketplace === true || !!offer.offer_id?.startsWith('market_');
}

function OfferSource({ offer }: { offer: Source }) {
  const global = isGlobal(offer);
  return <span className="by-scope" data-testid="offer-source" data-source={global ? 'global' : 'workspace'}>
    <Icon name={global ? 'globe' : 'workspace'} />{global ? 'Global marketplace' : 'Workspace'}
  </span>;
}

function deliveryLabel(o: Pick<Offer, 'lead_days' | 'delivery_status' | 'delivery_days' | 'delivery_route'>) {
  if (o.delivery_status === 'unsupported') return 'Outside delivery area';
  if (o.delivery_status === 'unconfirmed') return 'Delivery to destination unconfirmed';
  if (o.delivery_status === 'estimated' && o.delivery_days != null) {
    return `${o.delivery_days} ${o.delivery_days === 1 ? 'day' : 'days'} · ${o.delivery_route} estimate`;
  }
  return leadTime(o.lead_days);
}

// Match marketplace.py even for workspace catalogue rows and older saved drafts.
const certificateLabels = new Map([
  'ISO 9001', 'ISO 9001:2015', 'ISO 14001', 'ISO 22000', 'ISO 27001',
  'ISO/IEC 27001', 'ISO 45001', 'ISO 13485', 'IATF 16949', 'FSSC 22000',
  'FSSAI', 'FSSAI Form C', 'GST', 'GST REG-06', 'AGMARK', 'HACCP', 'GMP',
  'BIS', 'ISI', 'CE', 'RoHS',
  'GOTS', 'OEKO-TEX', 'OEKO-TEX STANDARD 100', 'GRS', 'FSC', 'PEFC',
  'India Organic', 'USDA Organic', 'Fairtrade', 'Halal', 'Kosher',
].map(label => [label.toLowerCase(), label]));

function Certification({ attributes: a }: { attributes?: Offer['attributes'] }) {
  const certified = a?.certified?.trim().toLowerCase();
  const types = new Set(a?.certifications?.split(',').map(type =>
    certificateLabels.get(type.trim().toLowerCase())).filter(Boolean));
  const ready = a?.upload_ready?.trim().toLowerCase();
  return <span className="by-coverage">
    <span>Certification · Unverified</span>
    {certified === 'yes' ? <>
      <span>Supplier claim · {types.size ? [...types].join(', ') : 'Type undisclosed'}</span>
      {(ready === 'yes' || ready === 'no') && <span>Willing to upload · {ready}</span>}
    </> : <span>{certified === 'no' ? 'Supplier reports none' : 'No declaration'}</span>}
  </span>;
}

function Coverage({ attributes: a }: { attributes?: Offer['attributes'] }) {
  if (!a) return null;
  const origin = [a.origin_city, a.origin_state, a.origin_country].filter(Boolean).join(', ');
  if (!origin && !a.interstate && !a.international) return null;
  const route = (key: 'interstate' | 'international') => {
    if (a[key] === 'no') return 'unavailable';
    if (a[key] !== 'yes') return 'unconfirmed';
    const days = a[key + '_days'];
    return days ? days + (days === '1' ? ' day' : ' days') : 'timing unconfirmed';
  };
  return <span className="by-coverage">
    {origin && <span>Ships from {origin}</span>}
    <span>Interstate · {route('interstate')}</span>
    <span>International · {route('international')}
      {a.international === 'yes' && a.export_countries && (a.export_countries === 'all'
        ? ' worldwide' : ' to ' + a.export_countries)}</span>
  </span>;
}

function leadTime(days: number | null) {
  return days == null ? 'Lead time unknown' : days + (days === 1 ? ' day' : ' days') + ' lead time';
}

const scopes = { all: 'All', workspace: 'Workspace', global: 'Global' };
type Scope = keyof typeof scopes;

// The server owns visibility and cross-workspace deduplication. Only match visible fields.
export function filterCatalogue(offers: Offer[], own: string[], query: string, scope: Scope, now = Date.now(), verifiedOnly = false) {
  const words = query.trim().toLowerCase().split(/\s+/);
  const seen = new Set<string>();
  const counts = { all: 0, workspace: 0, global: 0 };
  // There is no issuer verification source. Supplier fields cannot satisfy this filter.
  if (verifiedOnly) return { matches: [], counts };
  const matches = offers.filter(o => {
    if (seen.has(o.offer_id) || own.includes(o.supplier_id) ||
      (o.expires_at && !(Date.parse(o.expires_at) > now))) return false;
    seen.add(o.offer_id);
    const text = [o.product_name, o.supplier_name, o.profile_id, o.unit, o.currency].join(' ').toLowerCase();
    if (!words.every(word => text.includes(word))) return false;
    const source = isGlobal(o) ? 'global' : 'workspace';
    counts.all++;
    counts[source]++;
    return scope === 'all' || scope === source;
  });
  return { matches, counts };
}

function Catalogue({ session, select }: { session: Session; select: (offer: Offer) => void }) {
  const [offers, setOffers] = useState<Offer[]>();
  const [filter, setFilter] = useState('');
  const [scope, setScope] = useState<Scope>('all');
  const [verifiedOnly, setVerifiedOnly] = useState(false);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let active = true;
    setError('');
    setOffers(undefined);
    api<Offer[]>(session, '/catalogue?sourcing=true').then(rows => {
      if (active) setOffers(rows);
    }).catch(e => { if (active) setError(problem(e)); });
    return () => { active = false; };
  }, [session, attempt]);
  useLayoutEffect(() => {
    if (list.current) list.current.scrollTop = 0;
  }, [filter, scope, verifiedOnly]);
  const { matches, counts } = filterCatalogue(offers ?? [], session.supplier_ids, filter, scope, Date.now(), verifiedOnly);
  const filtered = verifiedOnly || !!filter.trim() || scope !== 'all';
  return <section className="by-panel by-catalogue" id="by-catalogue" aria-label="Published offers"
    data-testid="buyer-catalogue">
    <div className="by-row">
      <h2>Published offers</h2>
      <button type="button" className="by-link" disabled={!offers && !error} onClick={() => setAttempt(n => n + 1)}>
        <Icon name="refresh" />{error ? 'Retry' : 'Refresh'}
      </button>
    </div>
    {error ? <Notice>{error}</Notice> : !offers ? <p role="status">Loading offers…</p> : <>
      <div className="by-filter"><Icon name="search" />
        <input type="search" placeholder="Product, supplier or profile" aria-label="Filter catalogue" value={filter}
          onChange={e => setFilter(e.target.value)} />
      </div>
      <div className="by-scopes" role="group" aria-label="Filter by source">
        {(Object.keys(scopes) as Scope[]).map(key => <button type="button" key={key} aria-pressed={scope === key}
          onClick={() => setScope(key)}>{scopes[key]} <span>{counts[key]}</span></button>)}
      </div>
      <VerificationFilter checked={verifiedOnly} change={setVerifiedOnly} />
      <div className="by-sr" role="status">{matches.length} matching offers</div>
      <div className="by-list" ref={list}>
        {matches.map(o => <button type="button" className="by-product" key={o.offer_id} onClick={() => select(o)}>
          <span className="by-product-head">
            <strong>{o.product_name}</strong><span>{amount(o.price_minor, o.currency)} / {o.unit}</span>
          </span>
          <span className="by-origin"><OfferSource offer={o} />{o.supplier_name}</span>
          <span className="by-terms">{quantityLabel(o)} available · {leadTime(o.lead_days)} · {o.profile_id}</span>
          <Coverage attributes={o.attributes} />
          <Certification attributes={o.attributes} />
          <span className="by-product-foot">
            <small>{o.expires_at ? 'Expires ' + dateTime(o.expires_at) : 'Published ' + dateTime(o.published_at)}</small>
            <span>Use in request <Icon name="arrow" /></span>
          </span>
        </button>)}
        {!matches.length && <div className="by-empty">
          <p>{verifiedOnly ? verificationNotice : filtered ? 'No offers match these filters.' : 'No current offers in your workspace or the global marketplace.'}</p>
          {filtered && <button type="button" className="by-link" onClick={() => {
            setFilter(''); setScope('all'); setVerifiedOnly(false);
          }}>Clear filters</button>}
        </div>}
      </div>
      <p className="by-filter-note">Filters apply to this list. Your request searches both sources.</p>
    </>}
  </section>;
}

// The API helper resumes from the last sequence on network errors. Replay an early EOF
// from the beginning, retaining the visible log and never executing another search.
function followRun(session: Session, runId: string, version: number, signal: AbortSignal,
  publish: (log: ActivityEvent[]) => void, connection: (message: string) => void) {
  const seen = new Set<string>();
  const log: ActivityEvent[] = [];
  let retries = 0;
  let timer: number;
  signal.addEventListener('abort', () => clearTimeout(timer), { once: true });

  async function connect() {
    try {
      await events(session, runId, (e: ActivityEvent) => {
        if (signal.aborted || e.workspace_id !== session.workspace_id ||
          e.run_id !== runId || e.requirement_version !== version || seen.has(e.event_id) ||
          e.seq !== log.length + 1) return;
        seen.add(e.event_id);
        log.push(e);
        publish([...log]);
        connection('');
      }, signal);
    } catch {
      if (!signal.aborted) connection('Activity may be incomplete.');
      return;
    }
    if (signal.aborted || log.some(e => e.type === 'run.completed' || e.type === 'run.failed')) return;
    if (retries >= 2) return connection('Activity may be incomplete.');
    connection('Reconnecting activity…');
    timer = window.setTimeout(connect, 600 * 2 ** retries++);
  }
  void connect();
}

function Team({ log, running, complete, connection, replay }: {
  log: ActivityEvent[]; running: boolean; complete: boolean; connection: string;
  replay: () => void;
}) {
  const list = useRef<HTMLOListElement>(null);
  const [step, setStep] = useState(-1);
  useEffect(() => {
    const history = list.current;
    const row = history?.children[step];
    if (!history || !row || history.matches(':hover, :focus-within') ||
        history.querySelector('details[open]') || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const offset = row.getBoundingClientRect().top - history.getBoundingClientRect().top;
    history.scrollTop += offset - 4;
  }, [step]);
  const latest = log.at(-1);
  const calls = log.filter(e => e.type === 'tool.started').length;
  return <aside className="by-panel by-team" id="by-team" aria-label="Sourcing team">
    <SwarmStage events={log} complete={complete} running={running} onStep={setStep}/>
    {(running || !!log.length || !!connection) && <div className="by-activity" data-testid="activity">
      <div className="by-row"><h3>Activity</h3>
        <span className="by-metrics">{calls} tool {calls === 1 ? 'call' : 'calls'} · {log.length} events</span>
      </div>
      {connection && <p role="status">{connection} {connection.includes('incomplete') &&
        <button className="by-link" onClick={replay}>Reload activity</button>}</p>}
      {!log.length && <p>{running ? 'Waiting for the first task…' : 'No activity recorded.'}</p>}
      <div className="by-sr" role="status">{latest && title(latest) + ' · ' + latest.payload.summary}</div>
      <ol ref={list} tabIndex={0} aria-label="Task history">
        {log.map((e, i) => <li key={e.event_id} data-event={e.type} aria-current={step === i ? 'step' : undefined}>
          <details>
            <summary>
              <strong>{title(e)}</strong> <span>{e.payload.tool_name}</span>
              <time dateTime={e.occurred_at}>{new Date(e.occurred_at).toLocaleTimeString('en-GB')}</time>
              <p>{e.payload.summary}</p>
            </summary>
            <dl className="by-facts">
              <dt>Task</dt><dd>{e.task_id}</dd>
              {e.parent_task_id && <><dt>Parent</dt><dd>{e.parent_task_id}</dd></>}
              {e.payload.tool_name && <><dt>Tool</dt><dd>{e.payload.tool_name}</dd></>}
              {e.payload.call_id && <><dt>Call ID</dt><dd>{e.payload.call_id}</dd></>}
              {e.payload.error_code && <><dt>Error</dt><dd>{e.payload.error_code}</dd></>}
              {e.payload.source_ids?.length ? <><dt>Sources</dt><dd>{e.payload.source_ids.map(id =>
                id.startsWith('market_') ? 'Global marketplace' : id).join(', ')}</dd></> : null}
              {Object.entries(e.source_versions).filter(([id]) => !id.startsWith('market_')).map(([id, revision]) =>
                <div key={id}><dt>{id}</dt><dd>{revision}</dd></div>)}
            </dl>
          </details>
        </li>)}
      </ol>
    </div>}
  </aside>;
}

function EvidenceFiles({ session, offer, versions }: {
  session: Session; offer: Offer; versions?: Record<string, string>;
}) {
  const [files, setFiles] = useState<Evidence[]>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function load() {
    setBusy(true);
    setError('');
    try {
      const records = await api<Evidence[]>(session, '/files');
      setFiles(records.filter(f => f.status === 'published' && f.supplier_id === offer.supplier_id &&
        offer.evidence_ids.includes(f.file_id)));
    } catch (e) { setError(problem(e)); }
    finally { setBusy(false); }
  }
  async function save(file: Evidence) {
    setBusy(true);
    setError('');
    try { await download(session, file.file_id, file.name); }
    catch (e) { setError(problem(e)); }
    finally { setBusy(false); }
  }
  return <div className="by-evidence">
    {files ? <>
      <p>Supplier-reviewed records. Authenticity is unverified.</p>
      {files.map(f => f.scan_status !== 'clean' ||
        (f.certificate_check && !['reference_match', 'unsupported'].includes(f.certificate_check.status))
        ? <p key={f.file_id}>File unavailable pending a clean scan or corrected certificate.</p>
        : <div key={f.file_id}>
        <button className="by-link" disabled={busy} onClick={() => save(f)}><Icon name="download" />{f.name}</button>
        {f.certificate_check && <p>{f.certificate_check.status === 'reference_match'
          ? 'Format matches a reference' : 'Format unsupported'} · Authenticity unverified</p>}
        <p>{f.scope} · {f.reference} · Current revision {f.source_revision}</p>
        {versions?.[f.file_id] && versions[f.file_id] !== f.source_revision &&
          <p className="by-stale">This file has changed since the offer was recorded.</p>}
        <dl className="by-facts">{Object.entries(f.fields).map(([key, value]) =>
          <div key={key}><dt>{key}</dt><dd>{value || 'Unknown'}</dd></div>)}</dl>
      </div>)}
      {files.length < offer.evidence_ids.length && <p>Some evidence is unavailable.</p>}
    </> : <button className="by-link" disabled={busy} onClick={load}>
      {busy ? 'Loading…' : 'View evidence (' + offer.evidence_ids.length + ')'}
    </button>}
    {error && <Notice>{error}</Notice>}
  </div>;
}

export function OfferInfo({ session, offer: o, expanded = false, versions = o.evidence_revisions, historical }: {
  session: Session; offer: Offer; expanded?: boolean; versions?: Record<string, string>; historical?: boolean;
}) {
  const global = isGlobal(o);
  const evidence = global ? [] : o.evidence_ids;
  return <>
    <div className="by-row by-supplier">
      <div><div className="by-origin"><strong>{o.supplier_name}</strong><OfferSource offer={o} /></div>
        <p>{o.product_name}</p></div>
      <strong>{amount(o.price_minor, o.currency)} / {o.unit}</strong>
    </div>
    <div className="by-terms">
      <span>{quantityLabel(o)} available</span>
      <span>{deliveryLabel(o)}</span>
      <span>{o.observed_at ? 'Observed ' + dateTime(o.observed_at) : 'Observation date unknown'}</span>
    </div>
    <Coverage attributes={o.attributes} />
    <Certification attributes={o.attributes} />
    <details className="by-source" open={expanded}>
      <summary>Supplier record · {global ? 'Documents private' : evidence.length ? evidence.length + ' attached' : 'No evidence'}</summary>
      <dl className="by-facts">
        {!global && Object.entries(o.attributes)
          .filter(([key]) => !/certifi|upload[ _-]?ready|verifi|authentic|scan[ _-]?status/i.test(key))
          .map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value || 'Unknown'}</dd></div>)}
        <dt>Profile</dt><dd>{o.profile_id}</dd>
        {!global && <>
          <dt>Offer ID</dt><dd>{o.offer_id}</dd>
          <dt>Revision</dt><dd>{o.source_revision}</dd>
        </>}
        {o.received_at && <><dt>Received</dt><dd>{dateTime(o.received_at)}</dd></>}
        <dt>Published</dt><dd>{dateTime(o.published_at)}</dd>
        <dt>Expires</dt><dd>{dateTime(o.expires_at)}</dd>
        {evidence.map(id => <div key={id}>
          <dt>Evidence ID</dt><dd>{id}</dd>
          <dt>{historical ? 'Approved revision' : 'Evidence revision'}</dt>
          <dd>{versions?.[id] ?? 'Unavailable'}</dd>
        </div>)}
      </dl>
      {!!evidence.length && <EvidenceFiles session={session} offer={o} versions={versions} />}
    </details>
  </>;
}

export function RequirementInfo({ value: r }: { value: Requirement }) {
  return <div className="by-brief">
    <strong>{r.product_query}</strong>
    <p>{quantityLabel(r)} · {r.destination} · Due {r.deadline} (UTC)</p>
    <p>{r.budget_minor == null ? 'No budget set (' + r.currency + ')' : 'Budget ' + amount(r.budget_minor, r.currency)}
      {' · '}{r.profile_id} v{r.profile_version}</p>
    <p>Evidence required · {r.required_evidence.join(', ') || 'None'}</p>
  </div>;
}

function Modal({ title, close, locked, children }: {
  title: string; close: () => void; locked?: boolean; children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return <dialog className="by-modal" aria-labelledby="by-title" ref={ref}
    onCancel={e => { e.preventDefault(); if (!locked) close(); }}>
    <div className="by-row by-modal-head"><h2 id="by-title">{title}</h2>
      <button aria-label="Close" className="by-link" disabled={locked} onClick={close}><Icon name="close" /></button>
    </div>
    {children}
  </dialog>;
}

function Drafts({ session, close, created }: { session: Session; close: () => void; created?: Draft }) {
  const [drafts, setDrafts] = useState<Draft[]>();
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setError('');
    api<Draft[]>(session, '/drafts').then(rows => {
      if (active) setDrafts([...rows].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at)));
    }).catch(e => { if (active) setError(problem(e)); });
    return () => { active = false; };
  }, [session, attempt]);
  const rows = created && !drafts?.some(d => d.draft_id === created.draft_id) ? [created, ...(drafts ?? [])] : drafts;
  return <Modal title={created ? 'Draft created — not sent' : 'Saved drafts'} close={close}>
    <div className="by-body" data-testid="drafts">
      <p>Drafts stay in this workspace. No stock is reserved and no order is placed.</p>
      {error && <Notice>{error} <button className="by-link" onClick={() => setAttempt(n => n + 1)}>Retry</button></Notice>}
      {!rows && !error && <p role="status">Loading drafts…</p>}
      {rows?.length === 0 && <p>No drafts yet. Review an offer to save your first draft.</p>}
      {rows?.map(d => <details key={d.draft_id} className="by-draft" open={created?.draft_id === d.draft_id}>
        <summary>
          <strong>{d.offer.product_name} · {d.offer.supplier_name}</strong>
          <span className={d.stale ? 'by-stale' : ''}>{d.stale ? 'Outdated' : 'Current'}</span>
          <p className="by-origin"><OfferSource offer={d.offer} />{dateTime(d.created_at)} · {quantityLabel(d.requirement)}</p>
        </summary>
        <p>Draft ID · {d.draft_id}</p>
        <h3>Request v{d.requirement.requirement_version}</h3>
        <RequirementInfo value={d.requirement} />
        <OfferInfo session={session} offer={d.offer} versions={d.source_versions} historical expanded />
      </details>)}
    </div>
  </Modal>;
}

export function Unresolved({ fields }: { fields: string[] }) {
  return <>
    {!!fields.length && <div className="by-notice"><strong>Still to confirm</strong>
      <div>{fields.map(field => field.replaceAll('_', ' ')).join(' · ')}</div>
    </div>}
    {!fields.length && <p>Freight and taxes may change the total cost.</p>}
  </>;
}

function Review({ session, approval, proposal, invalid, invalidate, close, created }: {
  session: Session; approval: Approval; proposal: Proposal; invalid: boolean;
  invalidate: () => void; close: () => void; created: (draft: Draft) => void;
}) {
  const [key] = useState(() => crypto.randomUUID());
  const [now, setNow] = useState(Date.now);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [expired, setExpired] = useState(false);
  const seconds = Math.ceil((Date.parse(approval.expires_at) - now) / 1000);
  const timedOut = expired || !(seconds > 0);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);

  async function confirm() {
    if (busy || invalid || timedOut) return;
    setBusy(true);
    setError('');
    try {
      const result = await api<Draft>(session, '/approvals/' + approval.approval_id + '/confirm', {
        payload_hash: approval.payload_hash, approved: true, idempotency_key: key,
      });
      created(result);
    } catch (e) {
      const status = (e as { status?: number }).status;
      if (status === 409) invalidate();
      else if (status === 410) setExpired(true);
      else setError(problem(e) + ' Check saved drafts if you’re unsure whether it was created.');
      setBusy(false);
    }
  }

  return <Modal title="Review draft RFQ" locked={busy} close={close}>
    <div className="by-body">
      <h3>Request v{approval.requirement.requirement_version}</h3>
      <RequirementInfo value={approval.requirement} />
      <Unresolved fields={proposal.unresolved_fields} />
      <OfferInfo session={session} offer={approval.offer} versions={proposal.source_versions} expanded />
      <p>Approval saves a request for quotation. Nothing is sent, ordered or reserved.</p>
    </div>
    <div className="by-footer">
      {invalid ? <Notice>Supplier details or requirements changed. Run a new search.</Notice>
        : timedOut ? <Notice>This review expired. Open the offer again for a fresh review.</Notice>
        : <span>Review expires in {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</span>}
      {error && <Notice>{error}</Notice>}
      <div className="by-row">
        <button className="by-link" disabled={busy} onClick={close}>Back to offers</button>
        <button className="by-primary" data-testid="confirm-approval" disabled={invalid || timedOut || busy}
          onClick={confirm}><Icon name="check" />{busy ? 'Checking revisions…' : 'Approve and create draft RFQ'}</button>
      </div>
    </div>
  </Modal>;
}

export function CatalogueResults({ lookup, select }: {
  lookup: NonNullable<DeskSearch['catalogue']>; select?: (match: CatalogueMatch) => void;
}) {
  return <section className="by-panel by-preview" data-testid="catalogue-matches">
    <div className="by-row"><h2>{lookup.product}</h2><span>Catalogue preview</span></div>
    <p>{lookup.summary || (lookup.offers.length ? 'Published supplier offers' : 'No matching products.')}</p>
    {lookup.offers.map((o, index) => <div className="by-match" key={o.offer_id ?? index}>
      <div className="by-row by-supplier">
        <div><div className="by-origin"><strong>{o.supplier_name}</strong><OfferSource offer={o} /></div>
          <p>{o.product_name}</p></div>
        <strong>{amount(o.price_minor, o.currency)} / {o.unit}</strong>
      </div>
      <div className="by-terms">
        <span>{quantityLabel(o)} available</span>
        <span>{deliveryLabel(o)}</span>
        <span>{isGlobal(o) ? 'Documents private' : o.evidence_count ? o.evidence_count + ' attached' : 'No evidence'}</span>
      </div>
      <Coverage attributes={o.attributes} />
      <Certification attributes={o.attributes} />
      <small>{o.profile_id}{!isGlobal(o) && ' · Supplier revision ' + o.source_revision}</small>
      {select && <button className="by-link" onClick={() => select(o)}>Use in request <Icon name="arrow" /></button>}
    </div>)}
    {!!lookup.offers.length && <p>Search with your quantity and delivery details to check availability and evidence.</p>}
  </section>;
}

function Desk({ session }: { session: Session }) {
  const [desk, setDesk] = useState<DeskSearch>({ editing: !session.voice });
  const { phase, requirement, run, proposal, editing, conflict, error, catalogue, review, invalid } = desk;
  const [active, setActive] = useState(false);
  const [basket, setBasket] = useState<{ id: string; batch?: BuyerBatchEvent }>();
  // Several voice events can arrive before React renders the new basket.
  const batchReceived = useRef(false);
  const [browse, setBrowse] = useState(() => session.voice && window.matchMedia('(min-width: 961px)').matches);
  const [unit, setUnit] = useState('piece');
  const [seed, setSeed] = useState<FormSeed>();
  const [activity, setActivity] = useState<ActivityEvent[]>([]);
  const [connection, setConnection] = useState('');
  const [reload, setReload] = useState(0);
  const [approval, setApproval] = useState<Approval>();
  const [drafts, setDrafts] = useState(false);
  const [created, setCreated] = useState<Draft>();
  const [saved, setSaved] = useState<Record<string, Draft>>({});
  const mounted = useRef(false);
  const plannedKey = useRef<string | null>(null);
  const summary = useRef<HTMLDivElement>(null);
  const layout = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLButtonElement | null>(null);
  const draftsButton = useRef<HTMLButtonElement>(null);
  const running = phase === 'manual' || phase === 'voice';
  const locked = !!phase || !!review;
  const log = activity[0]?.run_id === run ? activity : [];
  const latest = log.at(-1);
  const version = requirement?.requirement_version;

  useLayoutEffect(() => {
    if (review || drafts || !opener.current) return;
    const button = opener.current;
    opener.current = null;
    if (button.isConnected && !button.disabled) button.focus();
    else (summary.current ?? draftsButton.current)?.focus();
  }, [review, drafts]);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  useEffect(() => {
    if (phase === 'manual') {
      summary.current?.focus({ preventScroll: true });
      if (layout.current && layout.current.getBoundingClientRect().top < 0) {
        layout.current.scrollIntoView({ block: 'start' });
      }
    }
  }, [phase]);

  // A voice run is already executing on the server. Only attach the public
  // activity stream here. Reconnects and late messages must never re-execute it.
  useEffect(() => {
    setConnection('');
    if (!run || !version) {
      setActivity([]);
      return;
    }
    const stream = new AbortController();
    followRun(session, run, version, stream.signal, next => {
      setActivity(previous => previous[0]?.run_id === run && previous.length >= next.length ? previous : next);
      setDesk(current => activityUpdate(current, next[next.length - 1]));
    }, setConnection);
    return () => stream.abort();
  }, [session, run, version, reload]);

  const onEvent = useCallback((event: ConversationEvent) => {
    if (event.type === 'search_started') {
      plannedKey.current = null;
      setSeed(undefined);
      setSaved({});
    }
    setDesk(current => conversationUpdate(current, event, session.supplier_ids));
  }, [session.supplier_ids]);
  const onActive = useCallback((value: boolean) => {
    setActive(value);
    if (value) {
      batchReceived.current = false;
      setBrowse(false);
    }
    if (!value) setDesk(interruptSearch);
  }, []);

  function invalidate() {
    setDesk(current => ({ ...current, invalid: true }));
    // A conflict can append an event after the original stream closed.
    setReload(value => value + 1);
  }

  async function update(previous: Requirement, brief: Brief) {
    const path = '/requests/' + previous.request_id;
    try {
      return await api<Requirement>(session, path,
        { ...brief, expected_version: previous.requirement_version }, 'PATCH');
    } catch (error) {
      const status = (error as { status?: number }).status;
      if (status && status !== 409 && status < 500) throw error;
      if (!mounted.current) return;
      setDesk(current => ({ ...current, invalid: true }));
      const result = await recoverEdit(previous, brief, () => api<Requirement>(session, path));
      if (result.state === 'unchanged') throw error;
      if (result.state === 'saved') return result.current;
      plannedKey.current = null;
      setDesk({ requirement: result.current, conflict: true, editing: true });
    }
  }

  async function search(brief?: Brief) {
    if (locked || active) return;
    setBrowse(false);
    let req = requirement;
    try {
      if (brief) {
        setDesk(current => ({ ...current, phase: 'saving', error: undefined }));
        req = requirement
          ? await update(requirement, brief)
          : await api<Requirement>(session, '/requests', brief);
        if (!req || !mounted.current) return;
        plannedKey.current = null;
        setSeed(undefined);
      }
      if (!req) return;
      setSaved({});
      setDesk({ requirement: req, phase: 'manual' });
      plannedKey.current ??= crypto.randomUUID();
      const { run_id } = await api<{ run_id: string }>(session, '/runs', {
        request_id: req.request_id, requirement_version: req.requirement_version,
        idempotency_key: plannedKey.current,
      });
      if (!mounted.current) return;
      plannedKey.current = null;
      setDesk(current => ({ ...current, run: run_id }));
      const result = await api<Proposal>(session, '/runs/' + run_id + '/execute', {});
      if (!matchesRequest(req, run_id, result)) return invalidate();
      if (result.offers.some(o => session.supplier_ids.includes(o.supplier_id))) {
        throw Error('This search included your own listings. Please retry.');
      }
      setDesk(current => ({ ...current, proposal: result }));
    } catch (e) {
      const status = (e as { status?: number }).status;
      const evidence = status === 422 && brief ? evidenceProblem(brief.required_evidence) : undefined;
      setDesk(current => ({ ...current, invalid: current.invalid || status === 409, error: evidence ?? problem(e) }));
    } finally {
      setDesk(current => ({ ...current, phase: undefined }));
    }
  }

  // Both the tool and the button queue a review. Disabling Voice releases
  // capture first. The single-offer confirmation requires a click in Review.
  useEffect(() => {
    if (!review || !proposal || active || approval) return;
    if (invalid) {
      setDesk(current => ({ ...current, review: undefined }));
      return;
    }
    let cancelled = false;
    api<Approval>(session, '/approvals', { run_id: proposal.run_id, offer_id: review.offer_id })
      .then(result => {
        if (cancelled) return;
        if (result.requirement.request_id !== proposal.request_id ||
            result.requirement.requirement_version !== proposal.requirement_version ||
            result.offer.offer_id !== review.offer_id || result.offer.source_revision !== review.source_revision) {
          return invalidate();
        }
        setApproval(result);
      }).catch(e => {
        if (cancelled) return;
        if ((e as { status?: number }).status === 409) invalidate();
        else setDesk(current => ({ ...current, review: undefined, error: problem(e) }));
      });
    return () => { cancelled = true; };
  }, [review, proposal, active, approval, invalid, session]);

  function closeReview() {
    setDesk(current => ({ ...current, review: undefined }));
    setApproval(undefined);
  }

  function edit(value?: FormSeed) {
    setBrowse(false);
    setSeed(value);
    setDesk(current => ({ ...current, editing: true, error: undefined }));
  }

  function startOver() {
    plannedKey.current = null;
    setDesk({ editing: !session.voice });
    setUnit('piece');
    setSeed(undefined);
    setSaved({});
  }

  function openDrafts(button: HTMLButtonElement) {
    opener.current = button;
    setDrafts(true);
  }

  return <div className="buyer-desk">
    <div className="by-row by-heading">
      <div><h1>Sourcing desk</h1>
        <p>{session.workspace_name || session.workspace_id} · Searches include workspace offers and the global marketplace.
          {session.supplier_ids.length > 0 && ' Your own listings are excluded.'}</p>
      </div>
      <div className="by-buttons">
        {!basket && !active && <button className="by-secondary" disabled={locked}
          onClick={() => setBasket({ id: crypto.randomUUID() })}><Icon name="plus" />Compare products</button>}
        {!basket && (requirement || catalogue) && !active &&
          <button className="by-link" disabled={locked} onClick={startOver}><Icon name="plus" />New request</button>}
        <button ref={draftsButton} className="by-secondary" data-testid="open-drafts" disabled={!!review || active}
          onClick={e => openDrafts(e.currentTarget)}><Icon name="drafts" />Saved drafts</button>
      </div>
    </div>
    <div ref={layout} className="by-layout" data-basket={!!basket}>
      {!basket && (running || latest || proposal || error) && <div className="by-progress" data-testid="mobile-progress">
        <div role="status">
          <strong>{invalid ? 'Search outdated' : error ? 'Check your request' : proposal
            ? proposal.offers.length + (proposal.offers.length === 1 ? ' offer' : ' offers')
            : latest ? title(latest) : 'Preparing search…'}</strong>
          <span>{error || latest?.payload.summary || requirement?.product_query}</span>
        </div>
        <a href={proposal || error || invalid ? '#by-results' : '#by-team'}>
          {proposal || error || invalid ? 'View details' : 'View team'} <Icon name="arrow" />
        </a>
      </div>}
      <div className="by-main">
        <div className="by-chat" style={basket && !active ? { display: 'none' } : undefined}>
          <Voice session={session} unit={editing ? unit : requirement?.unit ?? 'piece'}
            onApply={(draft, original) => edit({ draft, original })} onActive={onActive}
            onEvent={event => { if (!basket && !batchReceived.current) onEvent(event); }}
            onBuyerBatch={batch => {
              batchReceived.current = true;
              setBasket({ id: crypto.randomUUID(), batch });
              setDesk(current => ({ ...interruptSearch(current), review: undefined }));
              setApproval(undefined);
            }}
            disabled={!!review || drafts || phase === 'saving' || phase === 'manual' || (!!basket && !active)} />
          {!basket && !active && !locked && <>
            <div className="by-buttons by-tools">
              <button type="button" className="by-secondary" aria-expanded={browse}
                aria-controls={browse ? 'by-catalogue' : undefined} onClick={() => setBrowse(value => !value)}>
                <Icon name="globe" />{browse ? 'Hide offers' : 'Browse offers'}
              </button>
              {!editing && !requirement &&
                <button type="button" className="by-link" onClick={() => edit()}>
                  <Icon name="edit" />Use request form
                </button>}
            </div>
            {browse && <Catalogue session={session} select={edit} />}
          </>}
        </div>
        {basket && <BuyerBasket key={basket.id} session={session} batch={basket.batch} active={active}
          close={() => setBasket(undefined)} />}
        <div className="by-detail" id="by-results" style={basket ? { display: 'none' } : undefined}>
          {error && <Notice>{error}</Notice>}
          {invalid && !editing && <Notice>These results are outdated. Search again before reviewing offers.</Notice>}
          {catalogue && !editing && <CatalogueResults lookup={catalogue} select={!active && !locked ? edit : undefined} />}
          {editing ? <>
            {active && <p role="status">End the conversation to make changes in the form.</p>}
            <RequestForm key={requirement?.request_id ?? 'new'} previous={requirement}
              seed={seed} saving={phase === 'saving' || active} onSubmit={search} onUnit={setUnit}
              conflict={conflict} keepEdits={() => setDesk(current => ({ ...current, conflict: false }))}
              onCancel={() => {
                setDesk(current => ({ ...current, editing: false, error: undefined, conflict: false }));
                setSeed(undefined);
              }} />
          </> : requirement && <div className="by-panel by-summary" ref={summary} tabIndex={-1}>
            <div className="by-row">
              <h2>Request <small>v{requirement.requirement_version}</small></h2>
              {!active && <button className="by-link" disabled={locked} onClick={() => edit()}>
                <Icon name="edit" />Edit request
              </button>}
            </div>
            <RequirementInfo value={requirement} />
            {running ? <p role="status" className="by-searching">Checking published offers…</p>
              : active ? <p>Ask for a change here, or end the conversation to edit the request manually.</p>
              : <button className="by-link" disabled={locked} onClick={() => search()}>
                <Icon name="search" />{proposal || invalid ? 'Search again' : 'Retry search'}</button>}
          </div>}
          {!editing && proposal && <div className="by-results" data-testid="offers">
            <h2>{proposal.offers.length ? 'Offers (' + proposal.offers.length + ')' : 'No matching offers'}</h2>
            <p>{desk.summary || proposal.public_summary}</p>
            {proposal.offers.length ? <Unresolved fields={proposal.unresolved_fields} />
              : proposal.unresolved_fields.includes(verifiedCertificate) ? null : <p>Try another specification, unit or deadline.
                {!!requirement?.required_evidence.length && ' Check that each evidence value matches a reviewed field on a current, linked document.'}</p>}
            {proposal.offers.map((o, index) => <div className="by-panel by-offer" key={o.offer_id} data-testid="offer">
              <span className="by-number">Offer {index + 1}</span>
              <OfferInfo session={session} offer={o} versions={proposal.source_versions} />
              {saved[o.offer_id] ? <button className="by-link" disabled={active} onClick={e => openDrafts(e.currentTarget)}>
                <Icon name="check" />Draft saved · View drafts</button>
                : <button className="by-secondary" data-testid="review-offer" onClick={e => {
                    opener.current = e.currentTarget;
                    onEvent({ type: 'review_offer', run_id: proposal.run_id, offer_id: o.offer_id });
                  }} disabled={locked || invalid || !proposal.candidate_offer_ids.includes(o.offer_id)}>
                  {review?.offer_id === o.offer_id ? 'Preparing review…' : 'Review offer'}<Icon name="arrow" />
                </button>}
            </div>)}
          </div>}
        </div>
      </div>
      {!basket && <Team log={log} running={running} complete={!!proposal} connection={connection} replay={() => setReload(n => n + 1)} />}
    </div>
    {approval && proposal && !active && <Review session={session} approval={approval} proposal={proposal}
      invalid={!!invalid} invalidate={invalidate} close={closeReview}
      created={draft => {
        closeReview();
        setSaved(prev => ({ ...prev, [draft.offer.offer_id]: draft }));
        setCreated(draft);
        setDrafts(true);
      }} />}
    {drafts && <Drafts session={session} created={created} close={() => { setDrafts(false); setCreated(undefined); }} />}
  </div>;
}

export default function Buyer({ session }: { session: Session }) {
  return <Desk key={JSON.stringify([session.workspace_id, session.uid, session.roles, session.supplier_ids])} session={session} />;
}
