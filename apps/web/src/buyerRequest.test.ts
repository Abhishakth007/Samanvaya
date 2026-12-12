import { describe, expect, it } from 'vitest';
import { amount, budgetInput, evidenceProblem, recoverEdit, type Brief } from './buyerRequest';

describe('Buyer request values', () => {
  it.each([
    ['JPY', 1250, '1250', '1,250'],
    ['KWD', 1250, '1.250', '1.250'],
    ['KWD', Number.MAX_SAFE_INTEGER, '9007199254740.991', '.991'],
  ] as const)('honours %s minor units in buyer edits and comparisons', (currency, minor, input, display) => {
    expect(budgetInput(minor, currency)).toBe(input);
    expect(amount(minor, currency)).toContain(display);
  });
  it.each([
    [1, '0.01', '₹0.01'],
    [12500, '125.00', '₹125'],
    [9007199254740990, '90071992547409.90', '₹9,00,71,99,25,47,409.90'],
    [Number.MAX_SAFE_INTEGER, '90071992547409.91', '₹9,00,71,99,25,47,409.91'],
  ] as const)('keeps exact minor units for %i', (minor, input, display) => {
    expect(budgetInput(minor)).toBe(input);
    expect(amount(minor, 'INR')).toBe(display);
  });

  it('explains evidence limits using the field name and one-based position', () => {
    expect(evidenceProblem(['Quality', 'A'.repeat(161)])).toMatch(/evidence name 2.*160/);
    expect(evidenceProblem(Array(21).fill('a'))).toMatch(/20 required evidence/);
    expect(evidenceProblem(['📄'.repeat(160)])).toBeUndefined();
  });
});

describe('Interrupted request edits', () => {
  const brief: Brief = {
    product_query: 'Glass prism', destination: 'Kochi', profile_id: 'general', profile_version: 1,
    quantity: '1', unit: 'piece', deadline: '2030-04-10', currency: 'INR',
    budget_minor: null, required_evidence: ['Quality'],
  };
  const saved = { ...brief, request_id: 'req', requirement_version: 2 };
  const previous = { ...saved, destination: 'Pune', requirement_version: 1 };

  it('resumes an exact saved edit without a second write', async () => {
    expect(await recoverEdit(previous, brief, async () => ({ ...saved, required_evidence: ['Quality'] })))
      .toEqual({ state: 'saved', current: saved });
  });
  it.each([{ destination: 'Chennai' }, { required_evidence: [] }, { unit: 'kg' }, { budget_minor: 1 }])(
    'requires review for a concurrent change to %o', async change => {
      const current = { ...saved, ...change };
      expect(await recoverEdit(previous, brief, async () => current)).toEqual({ state: 'conflict', current });
    });
  it('allows retry if the first write never reached the server', async () => {
    expect(await recoverEdit(previous, brief, async () => previous)).toEqual({ state: 'unchanged' });
  });
  it('rejects an unrelated request or an older version', async () => {
    for (const change of [{ request_id: 'different' }, { requirement_version: 0 }]) {
      await expect(recoverEdit(previous, brief, async () => ({ ...saved, ...change }))).rejects.toThrow(/verify/);
    }
  });
});
