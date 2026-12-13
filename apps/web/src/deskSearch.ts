import type { Offer, Proposal } from './Buyer';
import type { Requirement } from './buyerRequest';
import type { ConversationEvent } from './Voice';
import type { ActivityEvent } from './swarm';

export type DeskSearch = {
  phase?: 'saving' | 'manual' | 'voice';
  requirement?: Requirement;
  run?: string;
  proposal?: Proposal;
  summary?: string;
  catalogue?: Extract<ConversationEvent, { type: 'catalogue' }>;
  review?: Offer;
  invalid?: boolean;
  error?: string;
  editing?: boolean;
  conflict?: boolean;
};

export function matchesRequest(req: Requirement, run: string, proposal: Proposal) {
  return proposal.run_id === run && proposal.request_id === req.request_id &&
    proposal.requirement_version === req.requirement_version;
}

export function interruptSearch(state: DeskSearch): DeskSearch {
  return state.phase === 'voice'
    ? { ...state, phase: undefined, error: 'Search interrupted. Retry the search or change your request.' }
    : state;
}

// WS messages can arrive together before React renders. Apply each to the latest
// state so that a review always refers to the exact search the buyer just saw.
export function conversationUpdate(state: DeskSearch, event: ConversationEvent, ownSuppliers: string[] = []): DeskSearch {
  if (state.review || state.phase === 'saving' || state.phase === 'manual') return state;
  switch (event.type) {
    case 'catalogue':
      // Preliminary listings replace the previous selection, even when a
      // follow-up needs more information before a new run can be started.
      return { catalogue: event };
    case 'search_started':
      if (state.run === event.run_id) return state;
      return { run: event.run_id, requirement: event.requirement, phase: 'voice' };
    case 'search_result': {
      const { proposal, requirement, summary } = event;
      if (state.phase !== 'voice' || !state.requirement || state.run !== proposal.run_id) return state;
      // Never renumber a mixed proposal. Voice offer numbers are server-bound.
      if (proposal.offers.some(o => ownSuppliers.includes(o.supplier_id))) {
        return { ...state, phase: undefined, error: 'This search included your own listings. Please retry.' };
      }
      if (!matchesRequest(state.requirement, state.run, proposal) ||
          !matchesRequest(requirement, state.run, proposal)) {
        return { ...state, phase: undefined, invalid: true };
      }
      return { ...state, phase: undefined, proposal, summary, error: undefined };
    }
    case 'review_offer': {
      const { proposal } = state;
      const offer = proposal?.offers.find(o => o.offer_id === event.offer_id);
      if (!offer || !proposal || state.invalid || state.phase || state.editing ||
          state.run !== event.run_id || proposal.run_id !== event.run_id ||
          !proposal.candidate_offer_ids.includes(offer.offer_id) ||
          proposal.source_versions[offer.offer_id] !== offer.source_revision) {
        return { ...state, error: 'This offer is unavailable for review. Check the latest search results.' };
      }
      return { ...state, review: offer, error: undefined };
    }
    case 'notice':
      return interruptSearch(state);
    case 'tool':
      if (event.state === 'started' && (event.name === 'lookup_catalogue' || event.name === 'search_offers')
          && state.proposal) return {};
      return event.name === 'search_offers' && event.state === 'completed' ? interruptSearch(state) : state;
  }
}

export function activityUpdate(state: DeskSearch, event: ActivityEvent): DeskSearch {
  if (state.run !== event.run_id || state.requirement?.requirement_version !== event.requirement_version) return state;
  if (event.type === 'source.changed' || event.type === 'approval.invalidated') {
    return { ...state, invalid: true, phase: state.phase === 'voice' ? undefined : state.phase };
  }
  if (event.type === 'run.failed' && state.phase === 'voice') return interruptSearch(state);
  return state;
}
