import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import Voice, { SupplierVoice, type LiveActivity } from './Voice';
import VoiceTeam, { addActivity, emptyActivity } from './VoiceTeam';

function event(agent: LiveActivity['agent'], state: LiveActivity['state'], tool = 'fill_listing'): LiveActivity {
  return { type: 'activity', agent, state, tool, label: agent + ' update' };
}

function panel(events: LiveActivity[], ended = false) {
  vi.stubGlobal('matchMedia', () => ({ matches: true }));
  return renderToStaticMarkup(<VoiceTeam activity={events.reduce(addActivity, emptyActivity)}
    ended={ended} supplier />);
}

describe('Conversation agent team', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('offers both desks a quiet starting state without inventing calls', () => {
    vi.stubGlobal('window', { WebSocket: class {} });
    const props = { session: { uid: 'u', workspace_id: 'w', workspace_name: 'Demo', email: '',
      roles: ['buyer', 'supplier'], supplier_ids: ['s'], voice: true, extraction: false }, onActive: vi.fn() };
    const buyer = renderToStaticMarkup(<Voice {...props} unit="kg" onApply={vi.fn()} onEvent={vi.fn()} />);
    const supplier = renderToStaticMarkup(<SupplierVoice {...props} onDraft={vi.fn()} />);
    for (const html of [buyer, supplier]) {
      expect(html).toContain('Agent activity');
      expect(html).not.toMatch(/Running|Completed|<canvas|History/);
    }
    expect(buyer).toContain('where should it arrive');
    expect(supplier).toContain('city, state and country');
    expect(buyer + supplier).not.toContain('up to 12 products');
    const basket = renderToStaticMarkup(<Voice {...props} unit="kg" onApply={vi.fn()} onEvent={vi.fn()}
      onBuyerBatch={vi.fn()} />);
    const listings = renderToStaticMarkup(<SupplierVoice {...props} onDraft={vi.fn()} onSupplierBatch={vi.fn()} />);
    expect(basket).toContain('unsent quote request separately');
    expect(listings).toContain('select which drafts to publish');
    expect(basket + listings).not.toMatch(/Running|Completed|History/);
    expect(renderToStaticMarkup(<Voice {...props} session={{ ...props.session, voice: false }}
      unit="kg" onApply={vi.fn()} onEvent={vi.fn()} />)).not.toContain('Agent activity');
  });

  it('shows real batch activity and keeps blocked checks visible', () => {
    for (const tool of ['prepare_basket', 'fill_listings']) {
      const html = panel([event('manager', 'started', tool), event('safety', 'blocked', tool)]);
      expect(html).toContain(tool);
      expect(html).toContain('Safety · Blocked');
      expect(html).toContain('role="status"');
      expect(html).not.toContain('Completed');
    }
  });

  it('pairs terminal events by agent and command, one start at a time', () => {
    const starts = [event('listing', 'started'), event('delivery', 'started'),
      event('delivery', 'started', 'lookup_catalogue'), event('delivery', 'started')];
    const running = starts.reduce(addActivity, emptyActivity);
    const after = addActivity(running, event('delivery', 'failed'));
    expect(after.pending.map(call => call.sequence)).toEqual([1, 3, 4]);
    expect(running.pending).toHaveLength(4);
    expect(panel(starts)).toContain('4 active');
    expect(panel(starts)).toContain('lookup_catalogue');
  });

  it('keeps the team visible after rapid results and isolates the next assignment', () => {
    const calls = [event('manager', 'started'), event('listing', 'started'), event('pricing', 'started'),
      event('pricing', 'failed'), event('listing', 'completed'), event('manager', 'completed')];
    const html = panel(calls);
    expect(html).toContain('data-return="true"');
    expect(html).toContain('Pricing · Failed');
    expect(html).toContain('Listing · Completed');
    expect(html).not.toContain('Running');
    expect(panel([...calls, event('manager', 'started')])).not.toMatch(/Listing ·|Pricing ·/);
  });

  it('shows a standalone block or failure without reporting a success', () => {
    for (const state of ['blocked', 'failed'] as const) {
      const html = panel([{ ...event('safety', state, 'check_request'), label: 'Stopped <tag>' }]);
      expect(html).toContain('data-state="' + state + '"');
      expect(html).toContain('check_request');
      expect(html).toContain('Stopped &lt;tag&gt;');
      expect(html).not.toMatch(/Running|Completed|<canvas|<tag>/);
    }
  });

  it('stops animation on disconnect without manufacturing a result', () => {
    const calls = [event('manager', 'started'), event('listing', 'started')];
    const live = panel(calls);
    expect(live).toContain('2 active');
    expect(live).toContain('Running');
    expect(live).toContain('listing update');
    const ended = panel(calls, true);
    expect(ended).toContain('Ended');
    expect(ended).toContain('Started');
    expect(ended).not.toMatch(/Running|Completed|2 active|<canvas/);
  });

  it('bounds history without losing an outstanding call', () => {
    let log = addActivity(emptyActivity, event('manager', 'started'));
    for (let n = 0; n < 45; n++) log = addActivity(log, event('pricing', 'completed'));
    expect(log.history).toHaveLength(40);
    expect(log.history[0].sequence).toBe(46);
    expect(log.pending).toHaveLength(1);
    expect(addActivity(log, event('manager', 'blocked')).pending).toEqual([]);
  });
});
