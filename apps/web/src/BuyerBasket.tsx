import { useEffect, useRef, useState } from 'react';
import type { Session } from './api';
import { OfferInfo, RequirementInfo, Unresolved, VerificationFilter } from './Buyer';
import {
  bounded, editRow, newRow, runItem, supplierGroups, verificationNotice,
  type Action, type BasketRow, type Fields,
} from './basketRequests';
import type { BuyerBatchEvent } from './Voice';
import './buyerBasket.css';

function ItemFields({ row, change }: { row: BasketRow; change: (patch: Partial<Fields>) => void }) {
  const f = row.fields;
  return <div className="by-basket-fields">
    <label className="wide">Product
      <input required maxLength={500} value={f.product} onChange={e => change({ product: e.target.value })} />
    </label>
    <label>Quantity<input required inputMode="decimal" maxLength={32} value={f.quantity}
      onChange={e => change({ quantity: e.target.value })} /></label>
    <label>Unit<input required maxLength={40} placeholder="kg, piece…" value={f.unit}
      onChange={e => change({ unit: e.target.value })} /></label>
    <label>Product profile<select value={f.profile} onChange={e => change({ profile: e.target.value })}>
      {!['general', 'food', 'textiles'].includes(f.profile) && <option value={f.profile}>Choose profile</option>}
      <option value="general">General</option><option value="food">Food</option><option value="textiles">Textiles</option>
    </select></label>
    <label className="wide">Deliver to<input required maxLength={300} value={f.destination}
      onChange={e => change({ destination: e.target.value })} /></label>
    <label>Deadline (UTC)<input type="date" required value={f.deadline} min={new Date().toISOString().slice(0, 10)}
      onChange={e => change({ deadline: e.target.value })} /></label>
    <label>Budget <small>Optional</small><input inputMode="decimal" value={f.budget}
      onChange={e => change({ budget: e.target.value })} /></label>
    <label>Currency<input required maxLength={3} value={f.currency}
      onChange={e => change({ currency: e.target.value.toUpperCase() })} /></label>
    <label className="wide">Required evidence <small>Optional</small>
      <input value={f.evidence} placeholder="Separate names with commas"
        onChange={e => change({ evidence: e.target.value })} />
    </label>
    <div className="wide">
      <VerificationFilter checked={f.verifiedOnly} change={verifiedOnly => change({ verifiedOnly })} />
      {f.verifiedOnly && <p>{verificationNotice}</p>}
    </div>
  </div>;
}

function needsReview(row: BasketRow, now: number) {
  return !row.review || (!row.uncertain && !(Date.parse(row.review.approval.expires_at) > now));
}

export default function BuyerBasket({ session, batch, active, close }: {
  session: Session; batch?: BuyerBatchEvent; active: boolean; close: () => void;
}) {
  const [rows, setRows] = useState(() => batch ? batch.items.map(newRow) : [newRow(), newRow()]);
  const [busy, setBusy] = useState<Action>();
  const [attempted, setAttempted] = useState(false);
  const [now, setNow] = useState(Date.now);
  const [closing, setClosing] = useState(false);
  const lock = useRef(false);
  const mounted = useRef(true);
  const heading = useRef<HTMLHeadingElement>(null);
  const disabled = !!busy || active || closing;
  const groups = supplierGroups(rows);
  const selected = groups.flat();
  const pending = selected.filter(row => needsReview(row, now));
  const editable = rows.filter(row => !row.draft && !row.uncertain);
  const saved = rows.filter(row => row.draft).length;
  const waiting = rows.some(row => row.review && !row.uncertain);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  useEffect(() => {
    if (!active) heading.current?.focus();
  }, [active]);
  useEffect(() => {
    if (!waiting) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [waiting]);

  function replace(row: BasketRow) {
    setRows(previous => previous.map(item => item.id === row.id ? row : item));
  }

  async function run(action: Action, items: BasketRow[]) {
    if (disabled || lock.current || !items.length) return;
    lock.current = true;
    setAttempted(true);
    setBusy(action);
    const ids = new Set(items.map(item => item.id));
    setRows(previous => previous.map(row => ids.has(row.id)
      ? { ...(action === 'compare' ? { id: row.id, fields: row.fields } : row), progress: 'Queued…', error: undefined }
      : row));
    try {
      await bounded(items, async row => {
        const next = await runItem(session, row, action, progress => {
          setRows(previous => previous.map(item => item.id === row.id ? { ...item, progress } : item));
        }, () => mounted.current);
        if (mounted.current) replace(next);
      });
    } finally {
      lock.current = false;
      if (mounted.current) {
        setNow(Date.now());
        setBusy(undefined);
      }
    }
  }

  return <section className="by-basket" aria-label="Multi-product comparison">
    <div className="by-panel by-basket-head">
      <div className="by-row">
        <h2 tabIndex={-1} ref={heading}>Compare products</h2>
        <button className="by-link" disabled={disabled} onClick={() => {
          if (rows.some(r => !r.draft)) setClosing(true);
          else close();
        }}>Back to single request</button>
      </div>
      {closing ? <div className="by-notice">
        <p>Leave this comparison? Unsaved items and selections will be cleared. Saved drafts stay in your workspace.</p>
        <div className="by-buttons">
          <button className="by-secondary" onClick={() => setClosing(false)}>Keep comparing</button>
          <button className="by-link" onClick={close}>Leave comparison</button>
        </div>
      </div> : active ? <p role="status">{batch?.summary} End the conversation to edit and compare these items.</p>
        : <p>Compare 2–12 items. Choose one offer per item and approve unsent drafts separately for each supplier.</p>}
      <div className="by-row">
        <div role="status">{rows.length} items · {selected.length} selected · {saved} drafts saved</div>
        {!!selected.length && <a href="#basket-review">Go to supplier review</a>}
        <button className="by-primary" disabled={disabled || !editable.length}
          onClick={() => run('compare', editable)}>{busy === 'compare' ? 'Comparing…' : 'Compare all'}</button>
      </div>
      {!!selected.length && <small>Comparing all again clears unsaved selections. Compare one item to keep the others.</small>}
    </div>

    <div className="by-basket-items">
      {rows.map((row, index) => {
        const proposal = row.result?.proposal;
        return <article key={row.id} className="by-panel by-form by-basket-item" aria-label={'Item ' + (index + 1)}>
          <div className="by-row">
            <h3>Item {index + 1}{row.fields.product && ' · ' + row.fields.product}</h3>
            {!row.draft && !row.uncertain && rows.length > 2 &&
              <button className="by-link" disabled={disabled} aria-label={'Remove item ' + (index + 1)}
                onClick={() => setRows(current => current.filter(item => item.id !== row.id))}>Remove</button>}
          </div>
          {row.draft ? <p role="status">Unsent draft saved · {row.draft.offer.supplier_name}
            {row.draft.stale && ' · Outdated'} · See Saved drafts</p> : <>
            {!row.uncertain && <details open={!proposal}>
              <summary>{proposal ? 'Edit request' : 'Request details'}</summary>
              <fieldset disabled={disabled} aria-label={'Request ' + (index + 1)}>
                <ItemFields row={row} change={patch => replace(editRow(row, patch))} />
              </fieldset>
            </details>}
            {row.progress && <p role="status">{row.progress}</p>}
            {row.error && <p className="by-stale" role="alert">{row.error}</p>}
            {row.result && proposal && <>
              <RequirementInfo value={row.result.requirement} />
              <p>{proposal.public_summary}</p>
              {!!proposal.offers.length && <Unresolved fields={proposal.unresolved_fields} />}
              {proposal.offers.map(offer => {
                const chosen = row.selected?.offer_id === offer.offer_id;
                return <div key={offer.offer_id} className="by-match">
                  <OfferInfo session={session} offer={offer} versions={proposal.source_versions} />
                  <button className="by-secondary" aria-pressed={chosen} disabled={disabled || row.uncertain}
                    onClick={() => replace({ ...row, selected: chosen ? undefined : offer, review: undefined, error: undefined })}>
                    {chosen ? 'Selected' : 'Choose'} · {offer.supplier_name}
                  </button>
                </div>;
              })}
            </>}
            {!row.uncertain && attempted && <button className="by-link" disabled={disabled}
              onClick={() => run('compare', [row])}>{row.error ? 'Retry' : 'Compare'} item {index + 1}</button>}
            {row.selected && <a href="#basket-review">Review selected offers</a>}
          </>}
        </article>;
      })}
      <div className="by-row">
        <button className="by-secondary" disabled={disabled || rows.length >= 12}
          onClick={() => setRows(previous => [...previous, newRow()])}>+ Add product</button>
        {!attempted && <button className="by-primary" disabled={disabled}
          onClick={() => run('compare', editable)}>Compare all {rows.length} items</button>}
      </div>
    </div>

    <aside className="by-panel by-basket-review" id="basket-review" tabIndex={-1} aria-label="Supplier approvals">
      <h2>Review by supplier</h2>
      <p>Each item creates one unsent RFQ draft. Nothing is sent, ordered or reserved.</p>
      {!selected.length && <p>Choose offers to group your requests here.</p>}
      {!!pending.length && <button className="by-secondary" disabled={disabled}
        onClick={() => run('review', pending)}>{busy === 'review' ? 'Checking revisions…' : 'Review selections'}</button>}
      {groups.map((group, index) => {
        const supplier = group[0].selected!;
        const ready = group.every(row => !needsReview(row, now));
        const retry = group.filter(row => row.uncertain);
        const items = retry.length ? retry : group;
        return <section key={group[0].id} className="by-basket-group">
          <h3>Supplier {index + 1} · {supplier.supplier_name}</h3>
          {group.map(row => <div key={row.id} className="by-basket-line">
            <strong>Item {rows.indexOf(row) + 1} · {row.selected!.product_name}</strong>
            {row.progress && <p role="status">{row.progress}</p>}
            {row.error && <p className="by-stale">{row.error}</p>}
            {row.review && (needsReview(row, now) ? <p>Review expired. Review again.</p> : <>
              <RequirementInfo value={row.review.approval.requirement} />
              <OfferInfo session={session} offer={row.review.approval.offer} versions={row.result!.proposal.source_versions} />
              <Unresolved fields={row.result!.proposal.unresolved_fields} />
              {!row.uncertain && <small>Review expires at {new Date(row.review.approval.expires_at).toLocaleTimeString()}</small>}
            </>)}
          </div>)}
          {(ready || !!retry.length) && <button className="by-primary" disabled={disabled}
            onClick={() => run('confirm', items)}>
            {retry.length ? 'Retry saving' : 'Approve'} {items.length} unsent RFQ {items.length === 1 ? 'draft' : 'drafts'} for {supplier.supplier_name}
            <span className="by-sr"> · Supplier {index + 1}</span>
          </button>}
        </section>;
      })}
    </aside>
  </section>;
}
