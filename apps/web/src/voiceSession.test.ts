import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { appendCaption, startVoice, type Caption } from './voiceSession';
import type { BuyerBatchEvent, CertificationHelpEvent, SupplierBatchEvent } from './Voice';

vi.mock('./api', () => ({ token: async () => 'test' }));

const listings: SupplierBatchEvent = {
  type: 'supplier_batch', summary: 'Two drafts to review',
  rows: [
    {fields: {product_name: 'Paper', certified: 'yes', certifications: 'FSC, PEFC', upload_ready: 'no'},
      missing: ['price'], summary: 'Price needed'},
    {fields: {product_name: 'Ink', certified: 'no'}, missing: ['quantity'], invalid: ['quantity'],
      summary: 'Check quantity'},
  ],
};
const basket: BuyerBatchEvent = {
  type: 'buyer_batch', summary: 'Two products',
  items: [
    {product: 'Paper', unit: 'kg', quantity: '40', budget: '800', currency: 'INR', profile: 'general',
      destination: 'Delhi', deadline: '2030-02-01', required_evidence: ['FSC', 'PEFC']},
    {product: 'Ink'},
  ],
};

describe('Live captions', () => {
  it('skips empty finals before a tool result and shows the next turn once', () => {
    const end = {type: 'assistant', text: '', final: true} as const;
    const pending = appendCaption([], end);
    expect(pending).toEqual([]);
    const answer = appendCaption(pending, {type: 'assistant', text: 'One offer.', final: false});
    expect(appendCaption(appendCaption(answer, end), end)).toEqual([{...end, text: 'One offer.'}]);
  });

  it('starts a fresh buyer line after a response even when an input final is missing', () => {
    const lines: Caption[] = [
      {type: 'transcript', text: 'Basmati Rice', final: false},
      {type: 'assistant', text: 'How much?', final: true},
    ];
    expect(appendCaption(lines, {type: 'transcript', text: '500 kg', final: true})
      .map(line => line.text)).toEqual(['Basmati Rice', 'How much?', '500 kg']);
  });

  it('keeps both speakers distinct across delayed final markers, typed follow-ups and interruptions', () => {
    let lines: Caption[] = [];
    for (const [type, text, final] of [
      ['transcript', 'Bas', false], ['transcript', 'mati Rice', false],
      ['assistant', 'How', false], ['transcript', '', true], ['assistant', ' much?', false],
      ['assistant', '', true], ['typed', '500 kg', true], ['assistant', 'Checking', false],
      ['assistant', '', true], ['assistant', 'One match.', true],
    ] as const) lines = appendCaption(lines, { type, text, final });
    expect(lines.map(line => line.text)).toEqual(['Basmati Rice', 'How much?', '500 kg', 'Checking', 'One match.']);
    expect(lines.every(line => line.final)).toBe(true);
  });
});

class Socket {
  static OPEN = 1;
  readyState = 1;
  send = vi.fn();
  close = vi.fn();
  onopen!: () => void;
  onmessage!: (event: {data: string | ArrayBuffer}) => void;
  onclose!: (event: {code: number}) => void;
  receive(data: unknown) {
    this.onmessage({data: data instanceof ArrayBuffer ? data : JSON.stringify(data)});
  }
}

function setup() {
  const socket = new Socket();
  const track = { enabled: true, stop: vi.fn() };
  const stream = {getTracks: () => [track], getAudioTracks: () => [track]};
  const getUserMedia = vi.fn(async () => stream);
  const port = { close: vi.fn(), onmessage: (_frame: {data: ArrayBuffer}) => {} };
  const mic = { port, disconnect: vi.fn(), connect: vi.fn() };
  const start = vi.fn(), stop = vi.fn();
  const audio = {
    currentTime: 1, close: vi.fn(async () => {}), resume: vi.fn(),
    audioWorklet: {addModule: vi.fn()}, createMediaStreamSource: () => ({connect: () => mic}),
    createBuffer: () => ({duration: .2, getChannelData: () => new Float32Array(2)}),
    createBufferSource: vi.fn(() => ({start, stop, connect: vi.fn(), disconnect: vi.fn(),
      onended: null as null | (() => void)})),
  };
  vi.stubGlobal('window', globalThis);
  vi.stubGlobal('location', {protocol: 'https:', host: 'test.local'});
  vi.stubGlobal('navigator', {mediaDevices: {getUserMedia}});
  vi.stubGlobal('WebSocket', class extends Socket { constructor() { super(); return socket; } });
  vi.stubGlobal('AudioContext', class { constructor() { return audio; } });
  vi.stubGlobal('AudioWorkletNode', class { constructor() { return mic; } });
  const callbacks = {
    phase: vi.fn(), done: vi.fn(), caption: vi.fn(), event: vi.fn(), speaking: vi.fn(), dictation: vi.fn(),
  };
  async function connect(mode: 'voice' | 'text' = 'voice', side: 'buyer' | 'supplier' = 'buyer') {
    const session = startVoice('workspace', mode, callbacks, side);
    await vi.advanceTimersByTimeAsync(0);
    socket.onopen();
    expect(JSON.parse(socket.send.mock.calls[0][0])).toEqual({
      wid: 'workspace', token: 'test', conversation: true, activity: true, ...(side === 'supplier' ? {side} : {}),
      ...(mode === 'text' ? {audio_output: false} : {}),
    });
    socket.receive({type: 'ready', seconds: 240});
    return session;
  }
  return { callbacks, connect, socket, track, port, getUserMedia, audio, start, stop, stream };
}

describe('Live conversation', () => {
  beforeEach(() => { vi.useFakeTimers(); });
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it('relays supplier draft snapshots without guessing, merging or publishing', async () => {
    const {connect, socket, callbacks, track} = setup();
    const session = await connect('voice', 'supplier');
    const tool = {type: 'tool', name: 'fill_listing', state: 'started'};
    const fields = {supplier_name: 'Sample Mill', product_name: 'Basmati Rice', quantity: '750', unit: 'kg'};
    const first = {type: 'supplier_draft', fields, missing: ['price', 'currency', 'lead_days'], summary: 'Stock noted'};
    const next = {type: 'supplier_draft', fields: {...fields, price: '74.50', currency: 'INR', lead_days: '3',
      expires_on: '2030-02-01'}, missing: [], summary: 'Ready to review'};
    socket.receive(tool);
    socket.receive(first);
    expect(session.send('INR 74.50 per kg, 3 days, expires 2030-02-01')).toBe(true);
    socket.receive(next);
    socket.receive({type: 'review_offer', offer_id: 'one', run_id: 'r'});
    socket.receive({type: 'tool', name: 'search_offers', state: 'started'});
    socket.receive({type: 'catalogue', offers: []});
    socket.receive({type: 'search_result', proposal: {}});
    expect(callbacks.event.mock.calls.map(([event]) => event)).toEqual([tool, first, next]);
    expect(callbacks.done).not.toHaveBeenCalled();
    expect(track.stop).not.toHaveBeenCalled();
    expect(socket.send).toHaveBeenCalledTimes(2);
    session.cancel();
    expect(track.stop).toHaveBeenCalledBefore(callbacks.done);
  });

  it('isolates supplier and buyer events in typed chat', async () => {
    const {connect, callbacks, socket} = setup();
    await connect('text');
    socket.receive({type: 'tool', name: 'fill_listing', state: 'started'});
    socket.receive({type: 'supplier_draft', fields: {}, missing: [], summary: ''});
    expect(callbacks.event).not.toHaveBeenCalled();
  });

  it('relays supplier certification help and specialist activity without changing the draft', async () => {
    const {connect, socket, callbacks, track} = setup();
    const session = await connect('voice', 'supplier');
    const tool = {type: 'tool', name: 'explain_certification', state: 'started'};
    const activity = {type: 'activity', tool: tool.name, agent: 'evidence', state: 'started', label: 'Checking guides'};
    const help: CertificationHelpEvent = {
      type: 'certification_help', summary: 'Check food eligibility.', sources: ['foscos', 'apeda', 'nsws'],
    };
    const general = {...help, summary: 'Ask your local regulator.', sources: []};
    const expected = [tool, activity, help, {...activity, state: 'completed'}, {...tool, state: 'completed'}, general];
    for (const event of expected) socket.receive(event);
    expect(callbacks.event.mock.calls.map(([event]) => event)).toEqual(expected);
    expect(callbacks.done).not.toHaveBeenCalled();
    expect(track.stop).not.toHaveBeenCalled();
    expect(socket.send).toHaveBeenCalledOnce();
    session.stop();
    socket.receive(help);
    expect(callbacks.event).toHaveBeenCalledTimes(expected.length);
  });

  it('never forwards supplier guidance, its tool or its activity to buyers', async () => {
    const {connect, socket, callbacks} = setup();
    await connect('text', 'buyer');
    socket.receive({type: 'tool', name: 'explain_certification', state: 'started'});
    socket.receive({type: 'activity', tool: 'explain_certification', agent: 'evidence', state: 'started', label: 'Check'});
    socket.receive({type: 'certification_help', summary: 'Check the product list.', sources: ['bis']});
    socket.receive({type: 'tool', name: 'explain_certification', state: 'completed'});
    expect(callbacks.event).not.toHaveBeenCalled();
  });

  it('rejects malformed guidance and forwards only the declared help fields', async () => {
    const {connect, socket, callbacks} = setup();
    const session = await connect('text', 'supplier');
    const help = {type: 'certification_help', summary: 'Check the product list.', sources: ['bis']};
    for (const sources of [undefined, null, 'bis', ['bis', 'https://example.invalid'], [1], [{}],
      ['constructor'], ['__proto__'], ['toString']]) {
      socket.receive({...help, sources});
    }
    for (const summary of [null, ' ', 1, []]) socket.receive({...help, summary});
    socket.receive({...help, url: 'https://example.invalid', certified: 'yes'});
    session.cancel();
    socket.receive(help);
    expect(callbacks.event).toHaveBeenCalledExactlyOnceWith(help);
  });

  it('keeps supplier batch drafts, correction flags and single certification answers separate', async () => {
    const {connect, socket, callbacks} = setup();
    const session = await connect('text', 'supplier');
    const single = {type: 'supplier_draft', ...listings.rows[0]};
    const tool = {type: 'tool', name: 'fill_listings', state: 'started'};
    const activity = {type: 'activity', tool: tool.name, agent: 'listing', state: 'started', label: 'Checking drafts'};
    const expected = [single, tool, activity, listings, {...tool, state: 'completed'}];
    socket.receive(basket);
    socket.receive({...tool, name: 'prepare_basket'});
    for (const event of expected) socket.receive(event);
    expect(callbacks.event.mock.calls.map(([event]) => event)).toEqual(expected);
    expect(callbacks.done).not.toHaveBeenCalled();
    expect(socket.send).toHaveBeenCalledOnce();
    session.stop();
    const corrected = {...listings, summary: 'Updated two drafts'};
    socket.receive(basket);
    socket.receive({...listings, rows: [listings.rows[0]]});
    socket.receive(corrected);
    expect(callbacks.event.mock.calls.map(([event]) => event)).toEqual([...expected, corrected]);
    session.cancel();
    socket.receive(listings);
    expect(callbacks.event).toHaveBeenCalledTimes(expected.length + 1);
  });

  it('relays a buyer basket and actual tool updates without searching or opening a review', async () => {
    const {connect, socket, callbacks, track} = setup();
    const session = await connect();
    const tool = {type: 'tool', name: 'prepare_basket', state: 'started'};
    const activity = {type: 'activity', tool: tool.name, agent: 'manager', state: 'completed', label: 'Items noted'};
    const full = {...basket, items: Array(6).fill(basket.items).flat()};
    const expected = [tool, basket, activity, {...tool, state: 'completed'}, full];
    socket.receive(listings);
    socket.receive({...tool, name: 'fill_listings'});
    for (const event of expected) socket.receive(event);
    expect(callbacks.event.mock.calls.map(([event]) => event)).toEqual(expected);
    expect(callbacks.done).not.toHaveBeenCalled();
    expect(track.stop).not.toHaveBeenCalled();
    expect(socket.send).toHaveBeenCalledOnce();
    session.stop();
    socket.receive(listings);
    socket.receive({...basket, items: [{approve: 'yes'}, {}]});
    socket.receive(basket);
    expect(callbacks.event.mock.calls.map(([event]) => event)).toEqual([...expected, basket]);
    socket.onclose({code: 1000});
    socket.receive(full);
    expect(callbacks.event).toHaveBeenCalledTimes(expected.length + 1);
  });

  it('ignores a finishing conversation after disposal on a workspace switch', async () => {
    const old = setup();
    const session = await old.connect('voice', 'supplier');
    session.stop();
    session.dispose();
    const current = setup();
    const next = startVoice('other-workspace', 'text', current.callbacks, 'supplier');
    await vi.advanceTimersByTimeAsync(0);
    current.socket.onopen();
    current.socket.receive({type: 'ready', seconds: 240});
    old.socket.receive(listings);
    old.socket.onclose({code: 1000});
    expect(old.callbacks.event).not.toHaveBeenCalled();
    expect(old.callbacks.done).not.toHaveBeenCalled();
    expect(current.callbacks.event).not.toHaveBeenCalled();
    current.socket.receive(listings);
    expect(current.callbacks.event).toHaveBeenCalledExactlyOnceWith(listings);
    next.cancel();
  });

  it('rejects malformed supplier batches in full without losing the next valid snapshot', async () => {
    const {connect, socket, callbacks} = setup();
    await connect('text', 'supplier');
    const row = listings.rows[0];
    for (const rows of [null, [row], Array(13).fill(row), [row, null], [row, []],
      [row, {...row, invalid: [false]}], [row, {...row, missing: 'price'}],
      [row, {...row, summary: null}], [row, {...row, published: true}]]) {
      socket.receive({...listings, rows});
    }
    for (const fields of [{supplier_id: 'other'}, {price: 2}, {certified: 'verified'},
      {upload_ready: 'maybe'}, {certifications: ['FSC']}, null, []]) {
      socket.receive({...listings, rows: [row, {...row, fields}]});
      socket.receive({type: 'supplier_draft', ...row, fields});
    }
    socket.receive({...listings, summary: {}});
    socket.receive(listings);
    expect(callbacks.event).toHaveBeenCalledExactlyOnceWith(listings);
    expect(callbacks.done).not.toHaveBeenCalled();
  });

  it('rejects buyer batches with invalid counts, nested data or extra authority fields', async () => {
    const {connect, socket, callbacks} = setup();
    await connect('text');
    const first = basket.items[0];
    for (const items of [undefined, {}, [first], Array(13).fill(first), [first, []], [first, null],
      [first, {quantity: 1}], [first, {product: {name: 'Ink'}}], [first, {supplier_id: 'other'}],
      [first, {required_evidence: 'FSC'}], [first, {required_evidence: [null]}], [first, {approve: 'yes'}]]) {
      socket.receive({...basket, items});
    }
    socket.receive({...basket, summary: false});
    socket.receive({...basket, workspace_id: 'other'});
    socket.receive(basket);
    expect(callbacks.event).toHaveBeenCalledExactlyOnceWith(basket);
    expect(callbacks.done).not.toHaveBeenCalled();
  });

  it('rejects unexpected supplier fields and non-string prices', async () => {
    const {connect, callbacks, socket} = setup();
    await connect('text', 'supplier');
    for (const fields of [{supplier_id: 'elsewhere'}, {price: 7450}, {published: true}]) {
      socket.receive({type: 'supplier_draft', fields, missing: [], summary: ''});
    }
    expect(callbacks.event).not.toHaveBeenCalled();
  });

  it('keeps listening through a catalogue and a manager run, then releases the mic before review', async () => {
    const {connect, socket, track, port, callbacks} = setup();
    const session = await connect();
    const requirement = {request_id: 'rice', product_query: 'Basmati Rice'};
    const events = [
      {type: 'tool', name: 'lookup_catalogue', state: 'started'},
      {type: 'catalogue', product: 'Basmati Rice', offers: [], summary: 'Checking rice'},
      {type: 'tool', name: 'lookup_catalogue', state: 'completed'},
      {type: 'notice', message: 'What quantity?'},
      {type: 'search_started', run_id: 'r', requirement},
      {type: 'search_result', requirement, proposal: {run_id: 'r', offers: []}, summary: 'Done'},
    ];
    for (const event of events) socket.receive(event);
    expect(callbacks.event.mock.calls.map(([event]) => event)).toEqual(events);
    expect(callbacks.done).not.toHaveBeenCalled();
    expect(track.stop).not.toHaveBeenCalled();
    const data = new ArrayBuffer(1280);
    port.onmessage({data});
    expect(socket.send).toHaveBeenLastCalledWith(data);
    expect(session.send('Review the first offer')).toBe(true);
    expect(socket.send).toHaveBeenLastCalledWith(JSON.stringify({type: 'message', text: 'Review the first offer'}));
    const review = {type: 'review_offer', offer_id: 'one', run_id: 'r'};
    socket.receive(review);
    expect(track.stop).toHaveBeenCalledBefore(callbacks.done);
    expect(callbacks.done.mock.invocationCallOrder[0]).toBeLessThan(callbacks.event.mock.invocationCallOrder.at(-1)!);
    expect(callbacks.event).toHaveBeenLastCalledWith(review);
    expect(socket.close).toHaveBeenCalledOnce();
    socket.receive(review);
    expect(callbacks.event).toHaveBeenCalledTimes(events.length + 1);
  });

  it('starts a typed-only session without audio and caps messages at 1000 characters', async () => {
    const {connect, socket, callbacks, getUserMedia, audio} = setup();
    const session = await connect('text');
    expect(session.send('  ')).toBe(false);
    expect(session.send('a'.repeat(1001))).toBe(false);
    expect(session.send('a'.repeat(1000))).toBe(true);
    expect(socket.send).toHaveBeenCalledTimes(2);
    socket.receive(new ArrayBuffer(4));
    socket.receive({type: 'assistant', text: 'Which city?', final: false});
    socket.receive({type: 'assistant', text: '', final: true});
    expect(callbacks.caption).toHaveBeenLastCalledWith({type: 'assistant', text: '', final: true});
    expect(getUserMedia).not.toHaveBeenCalled();
    expect(audio.resume).not.toHaveBeenCalled();
  });

  it('uses only server audio and ignores delayed microphone captions during playback', async () => {
    const speak = vi.fn();
    vi.stubGlobal('speechSynthesis', {speak});
    const {connect, socket, callbacks, stop} = setup();
    const session = await connect();
    socket.receive({type: 'assistant', text: 'Which product?', redirect: true, final: true});
    socket.receive(new ArrayBuffer(4));
    socket.receive({type: 'transcript', text: 'Rice', final: true});
    expect(stop).not.toHaveBeenCalled();
    expect(speak).not.toHaveBeenCalled();
    socket.receive({type: 'interrupted'});
    expect(stop).toHaveBeenCalledOnce();
    const event = {type: 'activity', agent: 'delivery', tool: 'fill_listing', state: 'started', label: 'Route check'};
    socket.receive(event);
    socket.receive({...event, agent: 'bogus'});
    expect(callbacks.event).toHaveBeenCalledExactlyOnceWith(event);
    session.cancel();
  });

  it('filters the outgoing stream and drops pending speech immediately on mute', async () => {
    const {connect, socket, port, getUserMedia} = setup();
    const session = await connect('voice', 'supplier');
    expect(getUserMedia).toHaveBeenCalledWith({audio: {
      channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: false,
    }});
    function send(peak: number) {
      const pcm = Int16Array.from({length: 640}, (_, i) => peak * Math.sin(i / 8));
      port.onmessage({data: pcm.buffer});
      return new Int16Array(socket.send.mock.calls.at(-1)![0]).some(Boolean);
    }
    expect([send(80), send(80), send(80)]).toEqual([false, false, false]);
    expect([send(1500), send(1500), send(1500)]).toEqual([false, true, true]);
    session.mute(true);
    expect(send(1500)).toBe(false);
    session.mute(false);
    expect([send(0), send(0)]).toEqual([false, false]);
    session.cancel();
  });

  it('sends the last two gated frames exactly once before Stop and ignores later mic frames', async () => {
    const {connect, socket, port, track, callbacks} = setup();
    const session = await connect();
    const frames = [1700, 1300, 80].map(peak =>
      Int16Array.from({length: 640}, (_, i) => peak * Math.sin(i / 8)).buffer);
    for (const data of frames) port.onmessage({data});
    expect(socket.send.mock.calls.at(-1)![0]).toBe(frames[0]);
    socket.send.mockClear();
    session.stop();
    session.stop();
    port.onmessage({data: frames[0]});
    expect(socket.send.mock.calls).toEqual([[frames[1]], [frames[2]], ['stop']]);
    expect(track.stop).toHaveBeenCalledOnce();
    expect(callbacks.phase).toHaveBeenLastCalledWith('finishing');
    socket.receive(basket);
    expect(callbacks.event).toHaveBeenCalledExactlyOnceWith(basket);
    expect(callbacks.done).not.toHaveBeenCalled();
  });

  it.each(['noise', 'mute', 'cancel', 'dispose'])('does not flush buffered sound on %s', async action => {
    const {connect, socket, port} = setup();
    const session = await connect();
    const peak = action === 'noise' ? 80 : 1800;
    const data = Int16Array.from({length: 640}, (_, i) => peak * Math.sin(i / 8)).buffer;
    port.onmessage({data});
    port.onmessage({data});
    socket.send.mockClear();
    if (action === 'mute') session.mute(true);
    if (action === 'cancel') session.cancel();
    if (action === 'dispose') session.dispose();
    session.stop();
    expect(socket.send.mock.calls).toEqual(action === 'noise' || action === 'mute' ? [['stop']] : []);
  });

  it('queues audio continuously, cuts it on interruption and blocks late audio and reviews on stop', async () => {
    const {connect, socket, track, start, stop, callbacks, port} = setup();
    const session = await connect();
    socket.receive(new ArrayBuffer(4));
    socket.receive(new ArrayBuffer(4));
    expect(start.mock.calls[1][0] - start.mock.calls[0][0]).toBeCloseTo(.2);
    socket.receive({type: 'interrupted'});
    expect(stop).toHaveBeenCalledTimes(2);
    expect(callbacks.speaking).toHaveBeenLastCalledWith(false);
    session.mute(true);
    expect(track.enabled).toBe(false);
    session.stop();
    expect(track.stop).toHaveBeenCalledOnce();
    expect(port.close).toHaveBeenCalledOnce();
    expect(socket.send).toHaveBeenLastCalledWith('stop');
    socket.receive(new ArrayBuffer(4));
    expect(start).toHaveBeenCalledTimes(2);
    socket.receive({type: 'review_offer', offer_id: 'late', run_id: 'r'});
    expect(callbacks.event).not.toHaveBeenCalled();
    socket.receive({type: 'transcript', text: 'Rice', final: true});
    expect(callbacks.caption).toHaveBeenLastCalledWith({type: 'transcript', text: 'Rice', final: true});
    socket.onclose({code: 1000});
    expect(callbacks.done).toHaveBeenCalledExactlyOnceWith('');
  });

  it('buffers once, plays adjacent chunks seamlessly and recovers from a short underrun', async () => {
    const {connect, socket, audio, start, callbacks} = setup();
    const session = await connect();
    const chunk = new ArrayBuffer(4);
    socket.receive(chunk);
    audio.currentTime = 1.24;
    socket.receive(chunk);
    expect(start.mock.calls[0][0]).toBeCloseTo(1.08);
    expect(start.mock.calls[1][0]).toBeCloseTo(1.28);
    const [first, second] = audio.createBufferSource.mock.results.map(result => result.value);
    first.onended!();
    expect(first.disconnect).toHaveBeenCalledOnce();
    expect(callbacks.speaking).toHaveBeenCalledExactlyOnceWith(true);
    audio.currentTime = 1.5;
    second.onended!();
    expect(callbacks.speaking).toHaveBeenLastCalledWith(false);
    socket.receive(chunk);
    expect(start.mock.calls[2][0]).toBeCloseTo(1.54);
    session.cancel();
  });

  it('cuts scheduled audio on sustained speech, keeps sending PCM and discards late reply chunks', async () => {
    const {connect, socket, audio, start, stop, callbacks, port} = setup();
    const session = await connect();
    const chunk = new ArrayBuffer(4);
    socket.receive(chunk);
    socket.receive(chunk);
    audio.currentTime = 1.1;
    const micFrame = (peak: number) => {
      audio.currentTime += .04;
      port.onmessage({data: Int16Array.from({length: 640}, (_, i) => peak * Math.sin(i / 8)).buffer});
    };
    micFrame(120);
    micFrame(1500);
    expect(stop).not.toHaveBeenCalled();
    micFrame(1500);
    expect(stop).toHaveBeenCalledTimes(2);
    for (const {value} of audio.createBufferSource.mock.results) {
      expect(value.disconnect).toHaveBeenCalledOnce();
      expect(value.onended).toBeNull();
    }
    expect(callbacks.speaking.mock.calls).toEqual([[true], [false]]);
    micFrame(1500);
    expect(new Int16Array(socket.send.mock.calls.at(-1)![0]).some(Boolean)).toBe(true);
    socket.receive(chunk);
    expect(start).toHaveBeenCalledTimes(2);
    socket.receive({type: 'interrupted'});
    expect(stop).toHaveBeenCalledTimes(2);
    socket.receive(chunk);
    expect(start.mock.calls[2][0]).toBeCloseTo(audio.currentTime + .08);
    expect(callbacks.done).not.toHaveBeenCalled();
    session.cancel();
  });

  it('never interrupts on muted frames and resumes after local overlap even without a server acknowledgement', async () => {
    const {connect, socket, audio, start, stop, port} = setup();
    const session = await connect('voice', 'supplier');
    const chunk = new ArrayBuffer(4);
    socket.receive(chunk);
    const data = Int16Array.from({length: 640}, (_, i) => 1600 * Math.sin(i / 8)).buffer;
    port.onmessage({data});
    session.mute(true);
    for (let i = 0; i < 4; i++) {
      port.onmessage({data});
      expect(socket.send).toHaveBeenLastCalledWith(new ArrayBuffer(1280));
    }
    session.mute(false);
    port.onmessage({data});
    expect(stop).not.toHaveBeenCalled();
    port.onmessage({data});
    expect(stop).toHaveBeenCalledOnce();
    audio.currentTime += .3;
    socket.receive(chunk);
    expect(start).toHaveBeenCalledTimes(2);
    expect(session.send('Change the quantity')).toBe(true);
    expect(stop).toHaveBeenCalledTimes(2);
    session.cancel();
  });

  it('plays a server safety redirect even during the late audio suppression window', async () => {
    const {connect, socket, start, stop, port, callbacks} = setup();
    const session = await connect();
    socket.receive(new ArrayBuffer(4));
    const data = Int16Array.from({length: 640}, (_, i) => 1800 * Math.sin(i / 8)).buffer;
    port.onmessage({data});
    port.onmessage({data});
    expect(stop).toHaveBeenCalledOnce();
    const redirect = {type: 'assistant', text: 'Please try again.', redirect: true, final: true};
    socket.receive(redirect);
    expect(callbacks.caption).toHaveBeenLastCalledWith(redirect);
    expect(start).toHaveBeenCalledOnce();
    socket.receive(new ArrayBuffer(4));
    expect(start).toHaveBeenCalledTimes(2);
    session.cancel();
  });

  it('recovers the next turn after a false detection even if the loud sound persists', async () => {
    const {connect, socket, audio, port, start, stop} = setup();
    const session = await connect();
    const data = Int16Array.from({length: 640}, (_, i) => 1800 * Math.sin(i / 8)).buffer;
    socket.receive(new ArrayBuffer(4));
    for (let i = 0; i < 12; i++) {
      audio.currentTime += .04;
      port.onmessage({data});
    }
    expect(stop).toHaveBeenCalledOnce();
    socket.receive({type: 'assistant', text: 'Which product?', final: true});
    socket.receive(new ArrayBuffer(4));
    expect(start).toHaveBeenCalledTimes(2);
    port.onmessage({data});
    port.onmessage({data});
    expect(stop).toHaveBeenCalledOnce();
    session.cancel();
  });

  it('releases a late permission grant even after cancellation', async () => {
    const {callbacks, getUserMedia, stream, track, socket} = setup();
    let grant!: () => void;
    getUserMedia.mockImplementation(() => new Promise(resolve => { grant = () => resolve(stream); }));
    const session = startVoice('workspace', 'voice', callbacks);
    await vi.advanceTimersByTimeAsync(0);
    session.cancel();
    grant();
    await vi.advanceTimersByTimeAsync(0);
    expect(track.stop).toHaveBeenCalledOnce();
    expect(socket.onopen).toBeUndefined();
    expect(callbacks.done).toHaveBeenCalledOnce();
  });

  it('releases audio on disconnect and ignores late events from an earlier workspace', async () => {
    const {connect, callbacks, track, socket, audio, port} = setup();
    const session = await connect('voice', 'supplier');
    socket.onclose({code: 4403});
    expect(track.stop).toHaveBeenCalledBefore(callbacks.done);
    expect(audio.close).toHaveBeenCalledOnce();
    expect(callbacks.done).toHaveBeenCalledWith(expect.stringContaining('workspace'));
    port.onmessage({data: new ArrayBuffer(1280)});
    socket.receive({type: 'supplier_draft', fields: {price: '72.50'}, missing: [], summary: ''});
    expect(session.send('Try again')).toBe(false);
    expect(socket.send).toHaveBeenCalledOnce();
    expect(callbacks.event).not.toHaveBeenCalled();
  });

  it('falls back without starting a socket when permission is denied', async () => {
    const {callbacks, getUserMedia, socket, audio} = setup();
    getUserMedia.mockRejectedValueOnce(new DOMException('Blocked', 'NotAllowedError'));
    startVoice('workspace', 'voice', callbacks);
    await vi.advanceTimersByTimeAsync(0);
    expect(audio.close).toHaveBeenCalledBefore(callbacks.done);
    expect(callbacks.done).toHaveBeenCalledWith(expect.stringContaining('microphone access'));
    expect(socket.onopen).toBeUndefined();
  });

  it('honors the advertised duration and completes a stalled stop', async () => {
    const {connect, socket, track, callbacks} = setup();
    await connect();
    await vi.advanceTimersByTimeAsync(230000);
    expect(track.stop).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(10000);
    expect(track.stop).toHaveBeenCalledOnce();
    expect(socket.close).toHaveBeenCalledOnce();
    expect(callbacks.done).toHaveBeenCalledOnce();
  });
});
