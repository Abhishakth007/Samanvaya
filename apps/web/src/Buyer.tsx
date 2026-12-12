import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { api, download, events, type Session } from './api';
import Voice from './Voice';
import './buyer.css';

type Requirement = {
  request_id: string;
  requirement_version: number;
  profile_id: string;
  profile_version: number;
  product_query: string;
  quantity: string;
  unit: string;
  budget_minor: number | null;
  currency: string;
  deadline: string;
  destination: string;
  required_evidence: string[];
};
type Brief = Omit<Requirement, 'request_id' | 'requirement_version'>;
type Offer = {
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
};
type Proposal = {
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
type Draft = Snapshot & { draft_id: string; created_at: string; stale: boolean };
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

const agents = {
  supplier: 'Supplier', evidence: 'Evidence', manager: 'Manager',
  alternatives: 'Alternatives', documents: 'Documents',
};
const labels = {
  'run.created': 'Run created', 'task.planned': 'Assigned', 'task.started': 'Started',
  'tool.started': 'Tool started', 'tool.completed': 'Tool finished', 'task.reported': 'Reported',
  'task.completed': 'Completed', 'task.failed': 'Failed', 'task.superseded': 'Superseded',
  'run.completed': 'Search complete', 'run.failed': 'Search failed',
  'source.changed': 'Source changed', 'approval.invalidated': 'Review invalidated',
};
type Agent = keyof typeof agents;
type ActivityEvent = {
  event_id: string; seq: number; workspace_id: string; run_id: string; requirement_version: number;
  task_id: string; parent_task_id: string | null; agent: Agent; type: keyof typeof labels;
  occurred_at: string; source_versions: Record<string, string>;
  payload: { summary: string; tool_name?: string; source_ids?: string[]; error_code?: string };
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

function amount(minor: number, currency: string) {
  return new Intl.NumberFormat('en-IN', {
    style: 'currency', currency, minimumFractionDigits: minor % 100 ? 2 : 0, maximumFractionDigits: 2,
  }).format(minor / 100);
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

function RequestForm({ session, previous, saving, onSubmit, onCancel, seed }: {
  session: Session; previous?: Requirement; saving: boolean; onSubmit: (brief: Brief) => void;
  onCancel?: () => void; seed?: Offer;
}) {
  const [query, setQuery] = useState(previous?.product_query ?? '');
  const [profile, setProfile] = useState(previous?.profile_id ?? 'general');
  const [unit, setUnit] = useState(previous?.unit ?? 'piece');
  const [currency, setCurrency] = useState(previous?.currency ?? 'INR');
  const [error, setError] = useState('');
  const input = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (seed) {
      setQuery(seed.product_name);
      setUnit(seed.unit);
      setProfile(seed.profile_id);
      setCurrency(seed.currency);
      input.current?.focus();
    }
  }, [seed]);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const read = (key: string) => String(values.get(key) ?? '').trim();
    const quantity = read('quantity');
    const budget = read('budget');
    const [whole, fraction = ''] = budget.split('.');
    const minor = budget ? Number(whole + fraction.padEnd(2, '0')) : null;
    if (!query.trim() || !unit.trim() || !read('destination')) {
      return setError('Enter a product, unit and delivery destination.');
    }
    if (!/^\d+(\.\d+)?$/.test(quantity) || !/[1-9]/.test(quantity)) {
      return setError('Enter a quantity above zero, such as 25 or 1.5.');
    }
    if (budget && (!/^\d+(\.\d{1,2})?$/.test(budget) || !Number.isSafeInteger(minor) || !minor)) {
      return setError('Enter a positive budget with up to two decimal places, or leave it blank.');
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
        {onCancel && <button className="by-link" type="button" onClick={onCancel}>Cancel</button>}
      </div>
      <div className="by-query">
        <label htmlFor="by-query">What do you need?</label>
        <textarea ref={input} id="by-query" required maxLength={500} rows={3} name="product_query" data-testid="product-query"
          placeholder="Describe a product, like recycled cardboard boxes with reinforced corners"
          value={query} onChange={e => setQuery(e.target.value)} />
        {!saving && <Voice session={session} onText={(text: string) => setQuery(text)} />}
      </div>
      <div className="by-grid">
        <label>Quantity<input required maxLength={32} inputMode="decimal" name="quantity" placeholder="e.g. 500"
          defaultValue={previous?.quantity} data-testid="quantity" /></label>
        <label>Unit<input required maxLength={40} name="unit" list="by-units" value={unit} onChange={e => setUnit(e.target.value)} /></label>
        <datalist id="by-units">{['piece', 'kg', 'g', 'm', 'litre', 'box', 'roll'].map(u => <option key={u}>{u}</option>)}</datalist>
        <label>Product profile<select name="profile_id" value={profile} onChange={e => setProfile(e.target.value)}>
          <option value="general">General</option><option value="textiles">Textiles</option><option value="food">Food</option>
        </select></label>
        <label>Deliver to<input required maxLength={300} name="destination" placeholder="City or address" defaultValue={previous?.destination} /></label>
        <label>Needed by <small>UTC</small><input required type="date" min={today()} name="deadline" defaultValue={previous?.deadline} /></label>
        <div>
          <label htmlFor="by-budget">Total budget <small>Optional</small></label>
          <div className="by-money">
            <input id="by-budget" name="budget" inputMode="decimal" placeholder="Amount"
              defaultValue={previous?.budget_minor == null ? '' : (previous.budget_minor / 100).toFixed(2)} />
            <input aria-label="Currency" name="currency" required maxLength={3} pattern="[A-Z]{3}"
              title="Three-letter currency code" value={currency} onChange={e => setCurrency(e.target.value.toUpperCase())} />
          </div>
        </div>
      </div>
      <label>Required evidence <small>Optional</small>
        <input name="evidence" placeholder="Separate document names with commas" defaultValue={previous?.required_evidence.join(', ')} />
      </label>
      {error && <Notice>{error}</Notice>}
      <div className="by-row by-actions">
        <span>Nothing is sent to suppliers.</span>
        <button className="by-primary" data-testid="find-offers" disabled={saving}>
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
    api<Offer[]>(session, '/catalogue').then(rows => {
      if (active) setOffers(rows.filter(o => !o.expires_at || Date.parse(o.expires_at) > Date.now()));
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

function Team({ log, running, complete, connection, replay, replaying, children }: {
  log: ActivityEvent[]; running: boolean; complete: boolean; connection: string;
  replay: () => void; replaying: boolean; children?: ReactNode;
}) {
  const [paused, setPaused] = useState(false);
  const list = useRef<HTMLOListElement>(null);
  const follow = useRef(true);
  useEffect(() => {
    if (!log.length) follow.current = true;
    if (list.current && follow.current) list.current.scrollTop = list.current.scrollHeight;
  }, [log]);
  const working = new Map<string, Agent>();
  const finished = new Set<Agent>();
  for (const event of log) {
    if (event.type === 'task.started') {
      finished.delete(event.agent);
      working.set(event.task_id, event.agent);
    }
    if (event.type === 'task.completed') finished.add(event.agent);
    if (event.type === 'task.failed' || event.type === 'task.superseded') finished.delete(event.agent);
    if (['task.completed', 'task.failed', 'task.superseded'].includes(event.type)) working.delete(event.task_id);
    if (['run.completed', 'run.failed'].includes(event.type)) working.clear();
  }
  const active = new Set(running ? working.values() : []);
  const latest = log.at(-1);
  const status = children ? 'Ready' : complete ? 'Complete' : running ? 'Searching' : 'Stopped';
  return <aside className={'by-panel by-team' + (paused || replaying ? ' by-paused' : '')} aria-label="Sourcing team">
    <div className="by-stage">
      <div className="by-row">
        <h2>Sourcing team</h2>
        <span className="by-status"><i />{status}</span>
      </div>
      <div className="by-bots">
        {(Object.keys(agents) as Agent[]).map(agent => <div key={agent}
          className={active.has(agent) ? 'by-working' : !children && finished.has(agent) ? 'by-done' : ''}>
          <img src={'/bots/' + agent + '.png'} alt="" />
          <span>{agents[agent]}</span>
          {active.has(agent) ? <small>Working</small> : !children && finished.has(agent) &&
            <small aria-label="Completed"><Icon name="check" /></small>}
        </div>)}
      </div>
    </div>
    {children ?? <div className="by-activity" data-testid="activity">
      <div className="by-row"><h3>Activity</h3>
        {running && <button className="by-link by-motion" onClick={() => setPaused(p => !p)}>
          <Icon name={paused ? 'play' : 'pause'} />{paused ? 'Resume' : 'Pause'} motion
        </button>}
      </div>
      {connection && <p role="status">{connection} {connection.includes('incomplete') &&
        <button className="by-link" onClick={replay}>Reload activity</button>}</p>}
      {!log.length && <p>{running ? 'Waiting for the first task…' : 'No activity recorded.'}</p>}
      <div className="by-sr" role="status">{latest && agents[latest.agent] + ' · ' + latest.payload.summary}</div>
      <ol ref={list} tabIndex={0} aria-label="Task history" onScroll={e => {
        const el = e.currentTarget;
        follow.current = el.scrollHeight - el.clientHeight - el.scrollTop < 32;
      }}>
        {log.map(e => <li key={e.event_id} data-event={e.type}>
          <details>
            <summary>
              <strong>{agents[e.agent]}</strong> <span>{labels[e.type]}</span>
              <time dateTime={e.occurred_at}>{new Date(e.occurred_at).toLocaleTimeString('en-GB')}</time>
              <p>{e.payload.summary}</p>
            </summary>
            <dl className="by-facts">
              <dt>Task</dt><dd>{e.task_id}</dd>
              {e.parent_task_id && <><dt>Parent</dt><dd>{e.parent_task_id}</dd></>}
              {e.payload.tool_name && <><dt>Tool</dt><dd>{e.payload.tool_name}</dd></>}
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

function EvidenceFiles({ session, offer }: { session: Session; offer: Offer }) {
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
        <p>{f.scope} · {f.reference} · Revision {f.source_revision}</p>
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

function OfferInfo({ session, offer: o, expanded = false, versions }: {
  session: Session; offer: Offer; expanded?: boolean; versions?: Record<string, string>;
}) {
  return <>
    <div className="by-row by-supplier">
      <div><strong>{o.supplier_name}</strong><p>{o.product_name}</p></div>
      <strong>{amount(o.price_minor, o.currency)} / {o.unit}</strong>
    </div>
    <div className="by-terms">
      <span>{quantityLabel(o)} available</span>
      <span>{o.lead_days == null ? 'Lead time unknown' : o.lead_days + ' days lead time'}</span>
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
          <dt>Evidence ID</dt><dd>{id}{versions?.[id] && ' · Revision ' + versions[id]}</dd>
        </div>)}
      </dl>
      {!!o.evidence_ids.length && <EvidenceFiles session={session} offer={o} />}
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
  useEffect(() => {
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
        <OfferInfo session={session} offer={d.offer} expanded />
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

function Desk({ session }: { session: Session }) {
  const [requirement, setRequirement] = useState<Requirement>();
  const [editing, setEditing] = useState(true);
  const [seed, setSeed] = useState<Offer>();
  const [phase, setPhase] = useState<'idle' | 'saving' | 'running'>('idle');
  const [log, setLog] = useState<ActivityEvent[]>([]);
  const [connection, setConnection] = useState('');
  const [replaying, setReplaying] = useState(false);
  const [run, setRun] = useState<string>();
  const [proposal, setProposal] = useState<Proposal>();
  const [approval, setApproval] = useState<Approval>();
  const [reviewing, setReviewing] = useState('');
  const [invalid, setInvalid] = useState(false);
  const [error, setError] = useState('');
  const [drafts, setDrafts] = useState(false);
  const [created, setCreated] = useState<Draft>();
  const [saved, setSaved] = useState<Record<string, Draft>>({});
  const controller = useRef<AbortController | null>(null);
  const mounted = useRef(false);
  const plannedKey = useRef<string | null>(null);
  const summary = useRef<HTMLDivElement>(null);
  const layout = useRef<HTMLDivElement>(null);
  const running = phase === 'running';
  const locked = phase !== 'idle' || !!reviewing;
  const stale = invalid || log.some(e => e.type === 'source.changed' || e.type === 'approval.invalidated');

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      controller.current?.abort();
    };
  }, []);
  useEffect(() => {
    if (!editing) summary.current?.focus({ preventScroll: true });
  }, [editing]);
  useEffect(() => {
    if (running && layout.current && layout.current.getBoundingClientRect().top < 0) {
      layout.current.scrollIntoView({ block: 'start' });
    }
  }, [running]);

  function watch(id: string, req: Requirement) {
    controller.current?.abort();
    const stream = new AbortController();
    controller.current = stream;
    setConnection('');
    followRun(session, id, req.requirement_version, stream.signal, setLog, setConnection);
  }

  function resetResults() {
    controller.current?.abort();
    setReplaying(false);
    setRun(undefined);
    setLog([]);
    setConnection('');
    setProposal(undefined);
    setInvalid(false);
    setSaved({});
    setError('');
  }

  async function search(brief?: Brief) {
    if (locked) return;
    let req = requirement;
    setError('');
    try {
      if (brief) {
        setPhase('saving');
        req = requirement
          ? await api<Requirement>(session, '/requests/' + requirement.request_id,
              { ...brief, expected_version: requirement.requirement_version }, 'PATCH')
          : await api<Requirement>(session, '/requests', brief);
        if (!mounted.current) return;
        setRequirement(req);
        plannedKey.current = null;
        setEditing(false);
        setSeed(undefined);
      }
      if (!req) return;
      resetResults();
      setPhase('running');
      plannedKey.current ??= crypto.randomUUID();
      const { run_id } = await api<{ run_id: string; status: string }>(session, '/runs', {
        request_id: req.request_id, requirement_version: req.requirement_version,
        idempotency_key: plannedKey.current,
      });
      if (!mounted.current) return;
      plannedKey.current = null;
      setRun(run_id);
      watch(run_id, req);
      const result = await api<Proposal>(session, '/runs/' + run_id + '/execute', {});
      if (result.run_id !== run_id || result.request_id !== req.request_id ||
          result.requirement_version !== req.requirement_version) {
        return setInvalid(true);
      }
      setProposal(result);
    } catch (e) {
      if ((e as { status?: number }).status === 409) setInvalid(true);
      setError(problem(e));
    } finally {
      setPhase('idle');
    }
  }

  async function review(offer: Offer) {
    if (!proposal || stale || locked) return;
    setReviewing(offer.offer_id);
    setError('');
    try {
      const result = await api<Approval>(session, '/approvals', {
        run_id: proposal.run_id, offer_id: offer.offer_id,
      });
      if (result.requirement.request_id !== proposal.request_id ||
          result.requirement.requirement_version !== proposal.requirement_version ||
          result.offer.offer_id !== offer.offer_id || result.offer.source_revision !== offer.source_revision) {
        return setInvalid(true);
      }
      setApproval(result);
    } catch (e) {
      if ((e as { status?: number }).status === 409) setInvalid(true);
      else setError(problem(e));
    } finally { setReviewing(''); }
  }

  function startOver() {
    resetResults();
    setRequirement(undefined);
    plannedKey.current = null;
    setEditing(true);
    setSeed(undefined);
  }

  return <div className="buyer-desk">
    <div className="by-row by-heading">
      <h1>Sourcing desk</h1>
      <div className="by-buttons">
        {requirement && <button className="by-link" disabled={locked} onClick={startOver}><Icon name="plus" />New request</button>}
        <button className="by-secondary" data-testid="open-drafts" disabled={!!reviewing}
          onClick={() => setDrafts(true)}><Icon name="drafts" />Saved drafts</button>
      </div>
    </div>
    <div ref={layout} className={'by-layout' + (running ? ' by-running' : '')}>
      <div className="by-main">
        {editing ? <RequestForm key={requirement?.request_id ?? 'new'} session={session} previous={requirement}
          seed={seed} saving={phase === 'saving'} onSubmit={search}
          onCancel={requirement ? () => { setEditing(false); setError(''); } : undefined} />
        : requirement && <div className="by-panel by-summary" ref={summary} tabIndex={-1}>
          <div className="by-row">
            <h2>Request <small>v{requirement.requirement_version}</small></h2>
            <button className="by-link" disabled={locked} onClick={() => { setEditing(true); setError(''); }}>
              <Icon name="edit" />Edit request
            </button>
          </div>
          <RequirementInfo value={requirement} />
          {running ? <p role="status" className="by-searching">Checking published offers…</p>
            : <button className="by-link" disabled={locked} onClick={() => search()}>
              <Icon name="search" />{proposal || stale ? 'Search again' : 'Retry search'}</button>}
        </div>}
        {error && <Notice>{error}</Notice>}
        {stale && !editing && !error && <Notice>These results are outdated. Search again before reviewing offers.</Notice>}
        {!editing && proposal && <div className="by-results" data-testid="offers">
          <h2>{proposal.offers.length ? 'Offers (' + proposal.offers.length + ')' : 'No matching offers'}</h2>
          <p>{proposal.public_summary}</p>
          {proposal.offers.length ? <Unresolved fields={proposal.unresolved_fields} />
            : <p>Edit your request to try another specification, unit or deadline.</p>}
          {proposal.offers.map(o => <div className="by-panel by-offer" key={o.offer_id} data-testid="offer">
            <OfferInfo session={session} offer={o} versions={proposal.source_versions} />
            {saved[o.offer_id] ? <button className="by-link" onClick={() => setDrafts(true)}>
              <Icon name="check" />Draft saved · View drafts</button>
              : <button className="by-secondary" data-testid="review-offer" onClick={() => review(o)}
                disabled={locked || stale || !proposal.candidate_offer_ids.includes(o.offer_id)}>
                {reviewing === o.offer_id ? 'Preparing review…' : 'Review offer'}<Icon name="arrow" />
              </button>}
          </div>)}
        </div>}
      </div>
      <Team log={log} running={running} complete={!!proposal} connection={connection} replaying={replaying}
        replay={() => { if (run && requirement) { setReplaying(true); watch(run, requirement); } }}>
        {editing ? <Catalogue session={session} select={o => setSeed({ ...o })} /> : null}
      </Team>
    </div>
    {approval && proposal && <Review session={session} approval={approval} proposal={proposal}
      invalid={stale} invalidate={() => setInvalid(true)} close={() => setApproval(undefined)}
      created={draft => {
        setApproval(undefined);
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
