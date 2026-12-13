import { describe, expect, it } from 'vitest';
import { activityUpdate, conversationUpdate, interruptSearch, type DeskSearch } from './deskSearch';
import type { Offer, Proposal } from './Buyer';
import type { Requirement } from './buyerRequest';
import type { ConversationEvent } from './Voice';
import type { ActivityEvent } from './swarm';

const requirement: Requirement = {
  request_id: 'request', requirement_version: 1, product_query: 'Basmati Rice', quantity: '25',
  unit: 'kg', destination: 'Pune', deadline: '2030-01-01', profile_id: 'food', profile_version: 1,
  currency: 'INR', budget_minor: null, required_evidence: [],
};
const offer: Offer = {
  offer_id: 'rice', supplier_id: 'mill', supplier_name: 'River Mill', product_name: 'Basmati Rice',
  profile_id: 'food', unit: 'kg', quantity: '100', price_minor: 12500, currency: 'INR', lead_days: 3,
  source_revision: 'rev1', attributes: {}, evidence_ids: [], observed_at: null, expires_at: null,
  published_at: '2026-12-01T00:00:00Z',
};
const proposal: Proposal = {
  request_id: 'request', requirement_version: 1, run_id: 'one', public_summary: 'One match',
  unresolved_fields: ['taxes'], candidate_offer_ids: ['rice'], offers: [offer], source_versions: { rice: 'rev1' },
};
const start = { type: 'search_started', run_id: 'one', requirement } as const;
const result = { type: 'search_result', requirement, proposal, summary: 'Base total INR 3125' } as const;
const review = { type: 'review_offer', run_id: 'one', offer_id: 'rice' } as const;
const catalogue: ConversationEvent = {
  type: 'catalogue', product: 'Basmati Rice', offers: [{ ...offer, evidence_count: 0 }], summary: 'Preliminary',
};
const run = (...events: ConversationEvent[]) => events.reduce<DeskSearch>((state, event) =>
  conversationUpdate(state, event), {});
const activity: ActivityEvent = {
  type: 'source.changed', event_id: 'event', seq: 1, agent: 'manager', run_id: 'one',
  requirement_version: 1, workspace_id: 'local', task_id: 'manager', parent_task_id: null,
  occurred_at: '2026-12-01T00:00:00Z', payload: { summary: 'Changed' }, source_versions: {},
};

describe('Conversational sourcing desk', () => {
  it('does not recommend or review the buyer’s own supplier records', () => {
    const own = conversationUpdate(run(start), result, ['mill']);
    expect(own.proposal).toBeUndefined();
    expect(conversationUpdate(own, review).review).toBeUndefined();
  });

  it('shows catalogue previews separately from executable results', () => {
    expect(run(catalogue)).toEqual({ catalogue });
    expect(run(catalogue, review).review).toBeUndefined();
    expect(run(catalogue, start)).toEqual({ run: 'one', phase: 'voice', requirement });
    expect(run(start, result, catalogue, review).review).toBeUndefined();
  });

  it('handles a burst of search and review events without approving anything', () => {
    const desk = run(catalogue, start, result, { type: 'tool', name: 'search_offers', state: 'completed' }, review);
    expect(desk).toMatchObject({ proposal, review: offer, summary: result.summary });
    expect(conversationUpdate(desk, { ...start, run_id: 'two' })).toBe(desk);
  });

  it('only accepts a matching run, request and version across follow-ups', () => {
    const changed = { ...requirement, request_id: 'revised', quantity: '80' };
    const next = { ...start, run_id: 'two', requirement: changed };
    const desk = run(start, result, next, result);
    expect(desk).toEqual({ phase: 'voice', run: 'two', requirement: changed });
    expect(conversationUpdate(desk, { ...result, requirement: changed,
      proposal: { ...proposal, run_id: 'two', request_id: 'revised' } }).proposal?.run_id).toBe('two');
    expect(run(start, { ...result, requirement: changed }).invalid).toBe(true);
    expect(run(start, { ...result, proposal: { ...proposal, requirement_version: 2 } }).invalid).toBe(true);
    expect(run(result).proposal).toBeUndefined();
  });

  it('rejects stale, ineligible and revision-mismatched reviews', () => {
    expect(run(start, result, { ...review, run_id: 'old' }).review).toBeUndefined();
    expect(run(start, result, { ...review, offer_id: 'other' }).review).toBeUndefined();
    for (const patch of [{ candidate_offer_ids: [] }, { source_versions: { rice: 'rev2' } }]) {
      expect(run(start, { ...result, proposal: { ...proposal, ...patch } }, review).review).toBeUndefined();
    }
    const current = run(start, result);
    expect(activityUpdate(current, { ...activity, run_id: 'old' })).toBe(current);
    expect(conversationUpdate(activityUpdate(current, activity), review).review).toBeUndefined();
    expect(run(start, result, { type: 'tool', name: 'search_offers', state: 'started' }, review).review).toBeUndefined();
  });

  it('unlocks on notice, disconnect, failure or a missing result and discards late results', () => {
    const pending = run(start);
    for (const interrupted of [interruptSearch(pending), run(start, { type: 'notice', message: 'Timeout' }),
      activityUpdate(pending, { ...activity, type: 'run.failed' }),
      run(start, { type: 'tool', name: 'search_offers', state: 'completed' })]) {
      expect(interrupted.phase).toBeUndefined();
      expect(interrupted.error).toBeTruthy();
      expect(conversationUpdate(interrupted, result).proposal).toBeUndefined();
      expect(conversationUpdate(interrupted, { ...start, run_id: 'retry' }).phase).toBe('voice');
    }
    expect(interruptSearch(run(start, result)).proposal).toEqual(proposal);
  });

  it('leaves a manual save or execution alone on late socket callbacks', () => {
    for (const phase of ['saving', 'manual'] as const) {
      const desk = { phase, requirement };
      expect(conversationUpdate(desk, start)).toBe(desk);
      expect(interruptSearch(desk)).toBe(desk);
    }
  });
});
