import { memo, useState } from 'react';
import { columns, deliveryDetails, label, money, productInput, startEdit, stockText,
  type Edit, type Evidence } from './supplierCatalogue';
import { reviewRow, selectable, type BatchRow } from './supplierBatchRows';

function QuickEntry({ name, supplierId, add, onEdit }: {
  name: string; supplierId: string; add: (rows: BatchRow[]) => boolean; onEdit: () => void;
}) {
  const [lines, setLines] = useState(() => [startEdit(''), startEdit('')]);
  return <form className="sp-quick" onChange={onEdit} onSubmit={event => {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const added = add(lines.filter(line => line.product_name || line.quantity || line.price).map(line => reviewRow({
      ...line, supplier_name: String(data.get('supplier')), currency: String(data.get('currency')).toUpperCase(),
    }, supplierId)));
    if (added) setLines([startEdit(''), startEdit('')]);
  }}>
    <div className="sp-grid">
      <label>Supplier name<input name="supplier" defaultValue={name} /></label>
      <label>Currency<input name="currency" defaultValue="INR" maxLength={3} /></label>
    </div>
    {lines.map((line, index) => <fieldset key={line.publishKey} className="sp-quick-line">
      <legend>Product {index + 1}</legend>
      {(['product_name', 'quantity', 'unit', 'price'] as const).map(key =>
        <label key={key}>{key === 'product_name' ? 'Name' : key === 'price' ? 'Unit price' : label(key)}
          <input value={line[key]} inputMode={key === 'price' || key === 'quantity' ? 'decimal' : 'text'}
            onChange={event => setLines(lines.map(item => item === line ? { ...line, [key]: event.target.value } : item))} />
        </label>)}
    </fieldset>)}
    <div className="sp-actions">
      <button className="sp-link" type="button" onClick={() => setLines([...lines, startEdit('')])}>Add line</button>
      <button type="submit" disabled={!lines.some(line => line.product_name || line.price || line.quantity)}>Review rows</button>
    </div>
    <small>Blank lines are skipped. Edit each row to add delivery, certifications or evidence.</small>
  </form>;
}

const RowDetails = memo(function RowDetails({ edit, files, supplierId }: { edit: Edit; files: Evidence[]; supplierId: string }) {
  let product;
  try { product = productInput(edit, supplierId); } catch { return null; }
  const fields = {
    Profile: label(product.profile_id), ...deliveryDetails(product),
    'Observed at': edit.observed_at || 'Unknown', Expires: edit.expires_at || 'Unknown',
    ...Object.fromEntries(edit.rows.filter(pair => pair.value).map(pair => ['Attribute · ' + pair.key, pair.value])),
    'Willing to upload': label(product.attributes.upload_ready || 'unknown'),
    Evidence: edit.evidence_ids.map(id => {
      const file = files.find(item => item.file_id === id);
      return file ? file.name + ' · ' + file.reference + ' · ' + file.source_revision : 'Unavailable';
    }).join('\n') || 'None linked',
  };
  return <details>
    <summary>Review details</summary>
    <dl>{Object.entries(fields).map(([key, value]) =>
      <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
  </details>;
});

const RowDescription = memo(function RowDescription({ edit, supplierId }: { edit: Edit; supplierId: string }) {
  try {
    const product = productInput(edit, supplierId);
    return stockText(product) + ' · ' + money(product) + ' per ' + product.unit;
  } catch {
    return [edit.quantity, edit.unit, edit.currency, edit.price].filter(Boolean).join(' ');
  }
});

type Props = {
  name: string; voice: boolean; add: (rows: BatchRow[]) => boolean;
  rows: BatchRow[]; files: Evidence[]; supplierId: string; saved: boolean; summary: string;
  change: (rows: BatchRow[]) => void; edit: (row?: BatchRow) => void; load: (file: File) => void;
  publish: () => void; close: () => void;
  // Present only when this supplier has a configured inventory connection.
  inventory?: () => void;
};

export default function SupplierBatch({ rows, files, supplierId, saved, summary, change, edit, load, publish, close,
  name, voice, add, inventory }: Props) {
  const [remove, setRemove] = useState('');
  const [quick, showQuick] = useState<boolean>();
  const expanded = quick ?? !rows.length;
  const ready = rows.filter(selectable);
  const count = ready.filter(row => row.selected).length;
  const published = rows.filter(row => row.published).length;
  const problems = rows.length - ready.length - published;
  return <div className="sp-batch">
    <div className="sp-body">
      <div>
        <h3>New products · {supplierId}</h3>
        <p>Publish selected products to this workspace. Unselected rows and problems stay in this tab until sign-out.</p>
        {!saved && <p role="alert" className="sp-warning">Tab storage is unavailable. Keep this page open to retain edits.</p>}
      </div>
      <div className="sp-batch-tools">
        <button type="button" aria-expanded={expanded} onClick={() => showQuick(!expanded)}>{expanded ? 'Hide entry form' : 'Add rows'}</button>
        <button type="button" onClick={() => edit()}>{voice ? 'Voice, text or full form' : 'Full product form'}</button>
        {inventory && <button type="button" onClick={inventory}
          title="Reads stock from your connected inventory system. Nothing is saved until you publish.">Import from inventory</button>}
        <details>
          <summary>Import CSV</summary>
          <a className="sp-link" download="catalogue-template.csv"
            href={'data:text/csv;charset=utf-8,' + encodeURIComponent(columns.join(',') + '\r\n')}>Download template</a>
          <p>Use unit prices in major currency units. Defaults are piece, INR and general. Add fields with
            attribute.origin_city, attribute.certified, attribute.certifications or attribute.upload_ready.</p>
          <label>CSV file<input type="file" accept=".csv,text/csv" onChange={event => {
            const file = event.target.files?.[0];
            if (file) load(file);
            event.target.value = '';
          }} /></label>
        </details>
      </div>
      <div hidden={!expanded}>
        <QuickEntry name={name} supplierId={supplierId} onEdit={() => showQuick(true)}
          add={items => {
            if (!add(items)) return false;
            showQuick(false);
            return true;
          }} />
      </div>
      <div role="status">
        {summary && <p>{summary}</p>}
        <strong>{ready.length} selectable · {problems} {problems === 1 ? 'needs' : 'need'} attention · {published} published</strong>
      </div>
      {ready.length > 0 && <label className="sp-check">
        <input type="checkbox" checked={count === ready.length} onChange={event =>
          change(rows.map(row => ({ ...row, selected: selectable(row) && event.target.checked })))} />
        Select all eligible rows
      </label>}
      {rows.map((row, i) => {
        const { edit: value, issue, pending, published: done } = row;
        const title = (i + 1) + '. ' + (value.product_name || 'Untitled product');
        return <section key={value.publishKey} className="sp-batch-row" aria-label={title}>
          <div>
            <label className="sp-check">
              <input type="checkbox" disabled={!selectable(row)} checked={!!row.selected && selectable(row)}
                onChange={e => change(rows.map(item => item === row ? { ...item, selected: e.target.checked } : item))} />
              <strong>{title}</strong>
            </label>
            <p>{value.supplier_name || 'Supplier missing'} · <RowDescription edit={value} supplierId={supplierId} /></p>
            <small>Certification unverified · {value.certified === 'yes' ? value.certifications || 'Types missing'
              : value.certified === 'no' ? 'None declared' : 'Unknown'}</small>
            {issue && <p className="sp-warning">{issue}</p>}
            {pending && !issue && <small>Awaiting publication confirmation</small>}
            {!done && <RowDetails edit={value} files={files} supplierId={supplierId} />}
          </div>
          <div className="sp-actions">
            {done ? <span className="sp-badge">Published</span> : <>
              {!pending && <button aria-label={'Edit ' + title} onClick={() => edit(row)}>Edit</button>}
              {remove === value.publishKey ? <>
                <button className="sp-link" onClick={() => setRemove('')}>Keep</button>
                <button onClick={() => { change(rows.filter(item => item !== row)); setRemove(''); }}>Confirm removal</button>
              </> : <button className="sp-link" aria-label={'Remove ' + title}
                onClick={() => setRemove(value.publishKey)}>Remove</button>}
            </>}
          </div>
        </section>;
      })}
    </div>
    <div className="sp-footer">
      <button onClick={close}>Close</button>
      <button className="sp-primary" disabled={!count} onClick={publish}>Publish selected ({count})</button>
    </div>
  </div>;
}
