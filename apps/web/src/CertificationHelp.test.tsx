import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import CertificationHelp from './CertificationHelp';
import type { CertificationHelpEvent } from './Voice';

const urls = {
  foscos: 'https://foscos.fssai.gov.in/',
  bis: 'https://www.bis.gov.in/product-certification/products-under-compulsory%20certification/?lang=en',
  nsws: 'https://www.nsws.gov.in/faqs',
  apeda: 'https://apeda.gov.in/Requirement_Export_Rice',
};

function links(html: string) {
  return Array.from(html.matchAll(/<a href="([^"]+)"/g), match => match[1]);
}

describe('Certification guidance', () => {
  it('starts collapsed on the form and explains the scope of all four official guides', () => {
    const html = renderToStaticMarkup(<CertificationHelp />);
    expect(html).toContain('<details><summary>What certificates might I need?</summary>');
    expect(html).toContain('Know Your Approvals');
    expect(html).toContain('Food business eligibility');
    expect(html).toContain('Products under compulsory certification');
    expect(html).toContain('Rice exports from India only');
    expect(html).toContain('Outside India, contact your local regulator');
    expect(html).toContain('leave the answer blank');
    expect(html).toContain('remain unverified');
    expect(links(html).sort()).toEqual(Object.values(urls).sort());
    expect(html.match(/rel="noopener noreferrer"/g)).toHaveLength(4);
  });

  it('shows chat guidance immediately and links only to the selected sources once', () => {
    const help: CertificationHelpEvent = {
      type: 'certification_help', summary: '<a href="https://example.invalid">Check eligibility</a>',
      sources: ['foscos', 'nsws', 'foscos'],
    };
    const html = renderToStaticMarkup(<CertificationHelp help={help} />);
    expect(html).not.toContain('<details');
    expect(html).toContain('role="status"');
    expect(html).toContain('&lt;a href=');
    expect(links(html)).toEqual([urls.foscos, urls.nsws]);
    expect(html).not.toContain('Rice exports');
  });

  it('keeps general guidance free of country-specific links', () => {
    const html = renderToStaticMarkup(<CertificationHelp help={{summary: 'Which country?', sources: []}} />);
    expect(html).toContain('Which country?');
    expect(html).toContain('remain unverified');
    expect(links(html)).toEqual([]);
  });
});
