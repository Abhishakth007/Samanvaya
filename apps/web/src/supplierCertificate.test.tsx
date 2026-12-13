import { renderToStaticMarkup as render } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { CertificationFields, CertificationSummary, CheckReport, UploadForm } from './Supplier';
import { marketplaceDetails, productInput, requiresCorrection, startEdit, uploadEvidence, type Evidence } from './supplierCatalogue';
import { applyListing, certificationQuestion, manualChanges } from './supplierListing';

const session = { workspace_id: 'local', uid: 'member' };
const claim = { certified: 'yes', certifications: 'ISO 9001, Local scheme', upload_ready: 'yes' };
const base = { ...startEdit('Mill'), product_name: 'Box', quantity: '3', price: '2' };
const edit = { ...base, ...claim };
const file: Evidence = {
  supplier_id: 'mill', file_id: 'paper', reference: 'Box', name: 'paper.pdf', scope: 'product',
  status: 'uploaded', source_revision: '1', scan_status: 'clean', fields: {},
  certificate_check: { status: 'reference_match', reference: 'Format A', pages: [2], checked_at: '2026-01-01T00:00:00Z',
    fields: { issuer: 'Example' }, findings: ['Check <issuer>'] },
};
function form() {
  const data = new FormData();
  data.set('file', new File(['test'], 'paper.pdf'));
  data.set('reference', 'Box');
  data.set('scope', 'product');
  data.set('purpose', 'certificate');
  data.set('claimed_supplier', ' Mill ');
  return data;
}

describe('Supplier certification', () => {
  it('asks for types and willingness conditionally and leaves the claim unverified', () => {
    const fields = (value: typeof edit) => render(<CertificationFields value={value} change={vi.fn()} upload={vi.fn()} active={false} />);
    expect(certificationQuestion(base)).toMatch(/any certifications/);
    expect(certificationQuestion({ ...base, certified: 'yes' })).toMatch(/Which/);
    expect(certificationQuestion({ ...edit, upload_ready: '' })).toMatch(/willing/);
    expect(fields(base)).not.toMatch(/Which certifications|Upload certificate/);
    expect(fields({ ...edit, upload_ready: 'no' })).not.toContain('Upload certificate');
    expect(fields(edit)).toContain('Upload certificate');
    expect(render(<CertificationSummary attributes={{}} />)).toContain('Unverified');
    expect(render(<UploadForm product={edit} supplierName="Mill" submit={vi.fn()} back={vi.fn()} />))
      .toMatch(/name="purpose" value="certificate".*name="claimed_supplier" value="Mill"/);
    expect(render(<UploadForm supplierName="Mill" submit={vi.fn()} back={vi.fn()} />)).toContain('>Certificate</option>');
    const replacement = render(<UploadForm supplierName="Mill" replacement={file} submit={vi.fn()} back={vi.fn()} />);
    expect(replacement).toContain('name="purpose" value="certificate"');
    expect(replacement).toContain('value="Box"');
  });

  it('protects edited claims from voice and excludes inactive values from offers and private names from listing previews', () => {
    const event = { type: 'supplier_draft' as const, fields: { ...claim, product_name: 'Box' }, missing: [], summary: '' };
    expect(applyListing(base, {}, event, base)).toMatchObject(claim);
    const no = { ...event, fields: { ...event.fields, certified: 'no' } };
    const { manual } = manualChanges({ manual: {} }, { certifications: 'Custom' });
    expect(applyListing({ ...edit, certifications: 'Custom' }, manual, no, edit).certifications).toBe('Custom');
    expect(productInput(applyListing(edit, {}, no, edit), 'mill').attributes).toEqual({ certified: 'no' });
    const offer = { ...productInput(edit, 'mill'), offer_id: '1', source_revision: '1',
      evidence_revisions: {}, published_at: '2026-01-01T00:00:00Z' };
    expect(startEdit('', offer)).toMatchObject({ ...claim, rows: [] });
    expect(marketplaceDetails(offer)['Certification (unverified)']).toBe('ISO 9001');
    expect(() => productInput({ ...edit, upload_ready: '' }, 'mill')).toThrow(/willing/);
    expect(() => productInput({ ...edit, rows: [{ key: 'Certified', value: 'yes' }] }, 'mill')).toThrow(/certification section/);
  });

  it.each(['reference_match', 'mismatch', 'unsupported', 'unavailable', 'not_certificate'] as const)(
    'shows findings as unverified for %s', status => {
      const result = { ...file, certificate_check: { ...file.certificate_check!, status } };
      const html = render(<CheckReport file={result} />);
      for (const text of ['Unverified', 'Format A', 'Pages 2', 'Check &lt;issuer&gt;', 'Example']) expect(html).toContain(text);
      expect(requiresCorrection(result)).toBe(!['reference_match', 'unsupported'].includes(status));
    });

  it('submits multipart checks, separates retry identities and reports rejections without publishing', async () => {
    const send = vi.fn().mockRejectedValueOnce(Object.assign(Error('Offline'), { status: 503 })).mockResolvedValue(file);
    await expect(uploadEvidence(session, 'mill', form(), send)).rejects.toThrow(/unavailable.*Retry/);
    const other = form();
    other.set('claimed_supplier', 'New business');
    await uploadEvidence(session, 'mill', other, send);
    const data = form();
    await expect(uploadEvidence(session, 'mill', data, send)).resolves.toBe(file);
    expect(data.get('idempotency_key')).toBe(send.mock.calls[0][0].get('idempotency_key'));
    expect(data.get('idempotency_key')).not.toBe(other.get('idempotency_key'));
    expect(data.get('claimed_supplier')).toBe('Mill');
    expect(data.get('supplier_id')).toBe('mill');
    expect(data.get('purpose')).toBe('certificate');
    send.mockRejectedValueOnce(Object.assign(Error('Unreadable certificate'), { status: 422 }));
    await expect(uploadEvidence(session, 'mill', form(), send)).rejects.toThrow(/rejected.*Unreadable/);
    await expect(uploadEvidence(session, 'mill', form(), async () => ({ ...file, certificate_check: null })))
      .rejects.toThrow(/check results/);
  });
});
