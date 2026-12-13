const guides = {
  nsws: {
    label: 'NSWS · Know Your Approvals',
    href: 'https://www.nsws.gov.in/faqs',
  },
  foscos: {
    label: 'FSSAI FoSCoS · Food business eligibility',
    href: 'https://foscos.fssai.gov.in/',
  },
  bis: {
    label: 'BIS · Products under compulsory certification',
    href: 'https://www.bis.gov.in/product-certification/products-under-compulsory%20certification/?lang=en',
  },
  apeda: {
    label: 'APEDA · Rice exports from India only',
    href: 'https://apeda.gov.in/Requirement_Export_Rice',
  },
};

export type CertificationSource = keyof typeof guides;

export function isCertificationSource(id: unknown): id is CertificationSource {
  return typeof id === 'string' && Object.hasOwn(guides, id);
}

type Guidance = { summary: string; sources: CertificationSource[] };

export default function CertificationHelp({ help }: { help?: Guidance }) {
  const sources = [...new Set((help?.sources ?? Object.keys(guides)).filter(isCertificationSource))];
  const content = <>
    {help ? <p role="status" dir="auto">{help.summary}</p> : <>
      <p>A certificate can show that a product or process meets a standard. Ask your buyer which proof they want.</p>
      <p>In India, start with Know Your Approvals. Check your exact product, where you operate and what
        you do, such as growing, packing or selling. Confirm what applies with the issuing authority.</p>
    </>}
    {sources.length > 0 && <nav aria-label="Official sources for India">
      <strong>India · Official guides</strong>
      <div className="sp-actions">
        {sources.map(id => <a key={id} href={guides[id].href} target="_blank" rel="noopener noreferrer">
          {guides[id].label}<span aria-hidden="true">↗</span>
        </a>)}
      </div>
    </nav>}
    <small>Outside India, contact your local regulator. If unsure, leave the answer blank.
      Certification claims remain unverified.</small>
  </>;
  if (help) return <section className="sp-cert-info" aria-label="Certification guidance">
    <strong>Certification guidance</strong>
    {content}
  </section>;
  return <details>
    <summary>What certificates might I need?</summary>
    <div className="sp-cert-info">{content}</div>
  </details>;
}
