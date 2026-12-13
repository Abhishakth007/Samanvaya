import { minorUnits } from './money';
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { api, download, events, type Session } from './api';
import Voice, { type CatalogueMatch, type ConversationEvent } from './Voice';
import type { SpeechDraft } from './buyerSpeech';
import { activityUpdate, conversationUpdate, interruptSearch, matchesRequest, type DeskSearch } from './deskSearch';
import { amount, budgetInput, evidenceProblem, recoverEdit, type Brief, type Requirement } from './buyerRequest';
import './buyer.css';
import SwarmStage from './SwarmStage';
import { title, type ActivityEvent } from './swarm';

export type Offer = {
  offer_id: string;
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
type Approval = Snapshot & { approval_id: string; payload_hash: string; expires_at: string };
type Draft = Snapshot & {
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
};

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

type FormSeed = Pick<Offer, 'product_name' | 'unit' | 'currency' | 'profile_id'>
  | { draft: SpeechDraft; original: string };

function RequestForm({ previous, saving, onSubmit, onCancel, seed, conflict, keepEdits, onUnit }: {
  previous?: Requirement; saving: boolean; onSubmit: (brief: Brief) => void;
  onCancel: () => void; seed?: FormSeed; conflict?: boolean; keepEdits: () => void; onUnit: (unit: string) => void;
}) {
  const [query, setQuery] = useState(previous?.product_query ?? '');
  const [quantity, setQuantity] = useState(previous?.quantity ?? '');
  const [destination, setDestination] = useState(previous?.destination ?? '');
  const [deadline, setDeadline] = useState(previous?.deadline ?? '');
  const [evidence, setEvidence] = useState(previous?.required_evidence.join(', ') ?? '');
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
      required_evidence: [...new Set(read('evidence').split(',').map(item => item.trim()).filter(Boolean))],
    });
  }

  return <form className="by-panel by-form" onSubmit={submit} data-testid="buyer-request">
    <fieldset disabled={saving}>
      <div className="by-row">
        <h2>{previous ? 'Edit request' : 'New request'}</h2>
        <button className="by-link" type="button" onClick={onCancel}>Cancel</button>
      </div>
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
          (160 characters each).</p>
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

function Catalogue({ session, select }: { session: Session; select: (offer: Offer) => void }) {
  const [offers, setOffers] = useState<Offer[]>();
  const [filter, setFilter] = useState('');
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setError('');
    api<Offer[]>(session, '/catalogue?sourcing=true').then(rows => {
      if (active) setOffers(rows.filter(o => !session.supplier_ids.includes(o.supplier_id) &&
        (!o.expires_at || Date.parse(o.expires_at) > Date.now())));
    }).catch(e => { if (active) setError(problem(e)); });
    return () => { active = false; };
  }, [session, attempt]);
  const matches = offers?.filter(o => (o.product_name + ' ' + o.supplier_name).toLowerCase().includes(filter.trim().toLowerCase()));
  return <div className="by-catalogue">
    <div className="by-row"><h3>Supplier catalogue</h3>{offers && <span>{offers.length} published</span>}</div>
    {error ? <Notice>{error} <button className="by-link" onClick={() => setAttempt(n => n + 1)}>Retry</button></Notice>
      : !offers ? <p role="status">Loading products…</p>
      : offers.length === 0 ? <p>No current offers. Published supplier products will appear here.</p>
      : <>
        <p>Select a product to fill in the request.</p>
        {offers.length > 3 && <div className="by-filter"><Icon name="search" />
          <input type="search" placeholder="Filter products or suppliers" aria-label="Filter catalogue" value={filter}
            onChange={e => setFilter(e.target.value)} /></div>}
        <div className="by-list">
          {matches?.map(o => <button key={o.offer_id} className="by-product" onClick={() => select(o)}>
            <span><strong>{o.product_name}</strong><small>{o.supplier_name}</small></span>
            <span>{amount(o.price_minor, o.currency)} / {o.unit}<small>{quantityLabel(o)} available</small></span>
            <Icon name="plus" />
          </button>)}
          {!matches?.length && <p>No matching products.</p>}
        </div>
      </>}
  </div>;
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
              {e.payload.source_ids?.length ? <><dt>Sources</dt><dd>{e.payload.source_ids.join(', ')}</dd></> : null}
              {Object.entries(e.source_versions).map(([id, revision]) =>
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
      <p>Current supplier records. Authenticity hasn’t been independently verified.</p>
      {files.map(f => <div key={f.file_id}>
        <button className="by-link" disabled={busy} onClick={() => save(f)}><Icon name="download" />{f.name}</button>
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

function OfferInfo({ session, offer: o, expanded = false, versions = o.evidence_revisions, historical }: {
  session: Session; offer: Offer; expanded?: boolean; versions?: Record<string, string>; historical?: boolean;
}) {
  return <>
    <div className="by-row by-supplier">
      <div><strong>{o.supplier_name}</strong><p>{o.product_name}</p></div>
      <strong>{amount(o.price_minor, o.currency)} / {o.unit}</strong>
    </div>
    <div className="by-terms">
      <span>{quantityLabel(o)} available</span>
      <span>{o.lead_days == null ? 'Lead time unknown' : o.lead_days + (o.lead_days === 1 ? ' day' : ' days') + ' lead time'}</span>
      <span>{o.observed_at ? 'Observed ' + dateTime(o.observed_at) : 'Observation date unknown'}</span>
    </div>
    <details className="by-source" open={expanded}>
      <summary>Supplier record · {o.evidence_ids.length ? o.evidence_ids.length + ' attached' : 'No evidence'}</summary>
      <dl className="by-facts">
        {Object.entries(o.attributes).map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{value || 'Unknown'}</dd></div>)}
        <dt>Profile</dt><dd>{o.profile_id}</dd>
        <dt>Offer ID</dt><dd>{o.offer_id}</dd>
        <dt>Revision</dt><dd>{o.source_revision}</dd>
        {o.received_at && <><dt>Received</dt><dd>{dateTime(o.received_at)}</dd></>}
        <dt>Published</dt><dd>{dateTime(o.published_at)}</dd>
        <dt>Expires</dt><dd>{dateTime(o.expires_at)}</dd>
        {o.evidence_ids.map(id => <div key={id}>
          <dt>Evidence ID</dt><dd>{id}</dd>
          <dt>{historical ? 'Approved revision' : 'Evidence revision'}</dt>
          <dd>{versions?.[id] ?? 'Unavailable'}</dd>
        </div>)}
      </dl>
      {!!o.evidence_ids.length && <EvidenceFiles session={session} offer={o} versions={versions} />}
    </details>
  </>;
}

function RequirementInfo({ value: r }: { value: Requirement }) {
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
          <p>{dateTime(d.created_at)} · {quantityLabel(d.requirement)}</p>
        </summary>
        <p>Draft ID · {d.draft_id}</p>
        <h3>Request v{d.requirement.requirement_version}</h3>
        <RequirementInfo value={d.requirement} />
        <OfferInfo session={session} offer={d.offer} versions={d.source_versions} historical expanded />
      </details>)}
    </div>
  </Modal>;
}

function Unresolved({ fields }: { fields: string[] }) {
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

function CatalogueResults({ lookup, select }: {
  lookup: NonNullable<DeskSearch['catalogue']>; select?: (match: CatalogueMatch) => void;
}) {
  return <section className="by-panel by-preview" data-testid="catalogue-matches">
    <div className="by-row"><h2>{lookup.product}</h2><span>Catalogue preview</span></div>
    <p>{lookup.summary || (lookup.offers.length ? 'Published supplier offers' : 'No matching products.')}</p>
    {lookup.offers.map((o, index) => <div className="by-match" key={index}>
      <div className="by-row by-supplier">
        <div><strong>{o.supplier_name}</strong><p>{o.product_name}</p></div>
        <strong>{amount(o.price_minor, o.currency)} / {o.unit}</strong>
      </div>
      <div className="by-terms">
        <span>{quantityLabel(o)} available</span>
        <span>{o.lead_days == null ? 'Lead time unknown' : o.lead_days + (o.lead_days === 1 ? ' day' : ' days') + ' lead time'}</span>
        <span>{o.evidence_count ? o.evidence_count + ' attached' : 'No evidence'}</span>
      </div>
      <small>{o.profile_id} · Supplier revision {o.source_revision}</small>
      {select && <button className="by-link" onClick={() => select(o)}>Use in request <Icon name="arrow" /></button>}
    </div>)}
    {!!lookup.offers.length && <p>Search with your quantity and delivery details to check availability and evidence.</p>}
  </section>;
}

function Desk({ session }: { session: Session }) {
  const [desk, setDesk] = useState<DeskSearch>({ editing: !session.voice });
  const { phase, requirement, run, proposal, editing, conflict, error, catalogue, review, invalid } = desk;
  const [active, setActive] = useState(false);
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
  // capture first. The only call to /confirm remains in Review's click handler.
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
        <p>{session.workspace_name} · {session.supplier_ids.length ? 'Your own listings are excluded.' : 'Published offers in this workspace'}</p>
      </div>
      <div className="by-buttons">
        {(requirement || catalogue) && !active &&
          <button className="by-link" disabled={locked} onClick={startOver}><Icon name="plus" />New request</button>}
        <button ref={draftsButton} className="by-secondary" data-testid="open-drafts" disabled={!!review || active}
          onClick={e => openDrafts(e.currentTarget)}><Icon name="drafts" />Saved drafts</button>
      </div>
    </div>
    <div ref={layout} className="by-layout">
      {(running || latest || proposal || error) && <div className="by-progress" data-testid="mobile-progress">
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
        <div className="by-chat">
          <Voice session={session} unit={editing ? unit : requirement?.unit ?? 'piece'}
            onApply={(draft, original) => edit({ draft, original })} onEvent={onEvent} onActive={onActive}
            disabled={!!review || drafts || phase === 'saving' || phase === 'manual'} />
          {!editing && !requirement && !active &&
            <button className="by-secondary by-manual" disabled={locked} onClick={() => edit()}>
              <Icon name="edit" />Use request form
            </button>}
        </div>
        <div className="by-detail" id="by-results">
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
            {!active && !locked && <div className="by-panel by-picker">
              <Catalogue session={session} select={edit} />
            </div>}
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
              : <p>Try another specification, unit or deadline.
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
      <Team log={log} running={running} complete={!!proposal} connection={connection} replay={() => setReload(n => n + 1)} />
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
