import { token } from './api';
import { isCertificationSource } from './CertificationHelp';
import { MicrophoneGate } from './microphoneGate';
import type { BuyerBatchEvent, CertificationHelpEvent, ConversationEvent, LiveActivity,
  SupplierBatchEvent, SupplierDraftEvent } from './Voice';

const listingFields = ['supplier_name', 'product_name', 'quantity', 'unit', 'price',
  'currency', 'profile_id', 'lead_days', 'expires_on', 'origin_city', 'origin_state', 'origin_country',
  'interstate', 'interstate_days', 'international', 'international_days', 'export_countries',
  'certified', 'certifications', 'upload_ready'] as const;
export type ListingField = typeof listingFields[number];

const basketFields = ['product', 'quantity', 'unit', 'destination', 'deadline', 'currency', 'budget', 'profile'] as const;
export type BasketField = typeof basketFields[number];

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function isStringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every(entry => typeof entry === 'string');
}

function isListingSnapshot(value: Record<string, unknown>) {
  return isRecord(value.fields) &&
    Object.entries(value.fields).every(([key, field]) =>
      listingFields.includes(key as ListingField) && typeof field === 'string' &&
      (key !== 'certified' && key !== 'upload_ready' || field === 'yes' || field === 'no')) &&
    isStringList(value.missing) && typeof value.summary === 'string';
}

function isBasketItem(value: unknown): value is BuyerBatchEvent['items'][number] {
  return isRecord(value) && Object.entries(value).every(([key, field]) =>
    key === 'required_evidence' ? isStringList(field) :
      basketFields.includes(key as BasketField) && typeof field === 'string');
}

// Keep problem drafts in order. A malformed frame must never produce a partial batch.
function isBatch(value: unknown): value is SupplierBatchEvent | BuyerBatchEvent {
  if (!isRecord(value) || typeof value.summary !== 'string') return false;
  const key = value.type === 'supplier_batch' ? 'rows' : 'items';
  if (Object.keys(value).some(name => !['type', key, 'summary'].includes(name))) return false;
  const entries = value[key];
  if (!Array.isArray(entries) || entries.length < 2 || entries.length > 12) return false;
  if (value.type === 'buyer_batch') return entries.every(isBasketItem);
  return value.type === 'supplier_batch' && entries.every(row => isRecord(row) &&
    Object.keys(row).every(name => ['fields', 'missing', 'invalid', 'summary'].includes(name)) &&
    (row.invalid === undefined || isStringList(row.invalid)) && isListingSnapshot(row));
}

export type Caption = { type: 'transcript' | 'assistant' | 'typed'; text: string; final: boolean };
export type Mode = 'voice' | 'text' | Recognizer;
type VoiceEvent = ConversationEvent | SupplierDraftEvent | SupplierBatchEvent | BuyerBatchEvent |
  CertificationHelpEvent | LiveActivity;
type Callbacks = {
  phase: (phase: Phase) => void;
  caption: (line: Caption) => void;
  speaking: (active: boolean) => void;
  dictation: (text: string) => void;
  event: (event: VoiceEvent) => void;
  done: (error: string) => void;
};

// Input and output finals can arrive out of order. Never join different speakers.
export function appendCaption(lines: Caption[], delta: Caption) {
  let index = lines.length - 1;
  while (index >= 0 && lines[index].type !== delta.type) {
    // A new buyer turn may follow a completed response without an input final.
    if (delta.type === 'transcript' && delta.text && lines[index].final) break;
    index--;
  }
  if (lines[index]?.type !== delta.type || lines[index].final) index = -1;
  if (index < 0) return delta.text.trim() ? [...lines, delta] : lines;
  const next = lines.slice();
  next[index] = { ...delta, text: lines[index].text + delta.text };
  return next;
}

export type Phase = 'idle' | 'starting' | 'listening' | 'finishing';
type Recognition = {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onstart: () => void;
  onresult: (e: { results: ArrayLike<{ 0: { transcript: string } }> }) => void;
  onerror: (e: { error: string }) => void;
  onend: () => void;
  start(): void;
  stop(): void;
  abort(): void;
};
export type Recognizer = new () => Recognition;

class Playback {
  private sources = new Set<AudioBufferSourceNode>();
  private next = 0;
  private quietUntil = 0;
  constructor(private audio: AudioContext, private speaking: (active: boolean) => void) {}

  get overlapping() { return this.sources.size > 0 || this.audio.currentTime < this.quietUntil; }

  bargeIn() {
    // Drop in-flight chunks while the user is talking. An already generated
    // turn may never get an interruption acknowledgement, so bound the wait.
    if (!this.sources.size) return;
    this.interrupt();
    this.quietUntil = this.audio.currentTime + .2;
  }

  play(bytes: ArrayBuffer) {
    if (!bytes.byteLength || bytes.byteLength % 2 || this.audio.currentTime < this.quietUntil) return;
    const pcm = new DataView(bytes);
    const buffer = this.audio.createBuffer(1, pcm.byteLength / 2, 24000);
    const samples = buffer.getChannelData(0);
    for (let i = 0; i < samples.length; i++) samples[i] = pcm.getInt16(2 * i, true) / 32768;
    const source = this.audio.createBufferSource();
    source.buffer = buffer;
    source.connect(this.audio.destination);
    source.onended = () => {
      source.disconnect();
      if (this.sources.delete(source) && !this.sources.size) this.speaking(false);
    };
    if (!this.sources.size) this.speaking(true);
    this.sources.add(source);
    // Buffer once per reply. Keep chunks contiguous and recover from a small
    // underrun without adding a full startup delay at each segment boundary.
    const now = this.audio.currentTime;
    const lead = this.next > 0 && now - this.next < .15 ? .04 : .08;
    const when = this.next > 0 && this.next >= now ? this.next : now + lead;
    source.start(when);
    this.next = when + buffer.duration;
  }

  interrupt() {
    for (const source of this.sources) {
      source.onended = null;
      source.stop();
      source.disconnect();
    }
    if (this.sources.size) this.speaking(false);
    this.sources.clear();
    this.next = this.quietUntil = 0;
  }
}

const unavailable = 'Live chat is unavailable. Use the form or try again.';
const permission = 'Allow microphone access to speak, or type your request.';
const errors: Record<number, string> = {
  4401: 'Sign in again to use live voice.',
  4403: 'You don’t have access to this conversation in this workspace.',
  4408: 'The voice session timed out.',
  4429: 'This session reached its input or tool limit. Start a new conversation.',
};

// Each connection owns its tracks, callbacks and timers, including late permission grants.
export function startVoice(wid: string, mode: Mode, callbacks: Callbacks, side: 'buyer' | 'supplier' = 'buyer') {
  let audio: AudioContext | undefined;
  let playback: Playback | undefined;
  let stream: MediaStream | undefined;
  let mic: AudioWorkletNode | undefined;
  const gate = new MicrophoneGate();
  let micMuted = false;
  let socket: WebSocket | undefined;
  let recognition: Recognition | undefined;
  let listening = false;
  let finishing = false;
  let disposed = false;
  let transcript = '';
  let timer = window.setTimeout(() => finish('Connection timed out. Please retry.'), 25000);

  function releaseAudio() {
    gate.reset();
    stream?.getTracks().forEach(track => track.stop());
    stream = undefined;
    mic?.port.close();
    mic?.disconnect();
    mic = undefined;
    playback?.interrupt();
    playback = undefined;
    void audio?.close().catch(() => {});
    audio = undefined;
  }

  function dispose() {
    if (disposed) return;
    disposed = true;
    window.clearTimeout(timer);
    releaseAudio();
    socket?.close();
    recognition?.abort();
  }

  function finish(error = '') {
    if (disposed) return;
    dispose();
    callbacks.done(error || (recognition && listening && !transcript.trim() ? 'No speech detected. Please try again.' : ''));
  }

  function stop() {
    if (disposed || finishing) return;
    if (!listening) return finish();
    finishing = true;
    const tail = mic && !micMuted ? gate.flush() : [];
    releaseAudio();
    callbacks.phase('finishing');
    window.clearTimeout(timer);
    timer = window.setTimeout(() => finish('Check the last few words of your transcript.'), 4000);
    try {
      if (recognition) recognition.stop();
      else if (socket?.readyState === WebSocket.OPEN) {
        for (const frame of tail) socket.send(frame);
        socket.send('stop');
      } else finish(unavailable);
    } catch {
      finish(unavailable);
    }
  }

  function send(value: string) {
    const text = value.trim();
    if (disposed || finishing || !listening || !text || text.length > 1000 ||
      socket?.readyState !== WebSocket.OPEN) return false;
    try {
      socket.send(JSON.stringify({ type: 'message', text }));
    } catch {
      finish(unavailable);
      return false;
    }
    playback?.interrupt();
    callbacks.caption({ type: 'typed', text, final: true });
    return true;
  }

  function mute(muted: boolean) {
    micMuted = muted;
    gate.reset();
    stream?.getAudioTracks().forEach(track => { track.enabled = !muted; });
  }

  function ready(seconds: number) {
    listening = true;
    window.clearTimeout(timer);
    timer = window.setTimeout(stop, Math.max(1, seconds - 5) * 1000);
    callbacks.phase('listening');
  }

  function capture(context: AudioContext, input: MediaStream, ws: WebSocket) {
    mic = new AudioWorkletNode(context, 'buyer-mic', { channelCount: 1, channelCountMode: 'explicit' });
    mic.onprocessorerror = () => finish(unavailable);
    mic.port.onmessage = frame => {
      if (disposed || finishing || ws.readyState !== WebSocket.OPEN) return;
      if (ws.bufferedAmount > 32000) return finish('Connection is too slow for live voice.');
      if (micMuted) return ws.send(new ArrayBuffer(1280));
      const pcm = gate.process(frame.data, !!playback?.overlapping);
      if (gate.interrupting) playback?.bargeIn();
      ws.send(pcm);
    };
    // The processor writes only to its message port. Its audio output is silent.
    context.createMediaStreamSource(input).connect(mic).connect(context.destination);
  }

  async function start() {
    if (typeof mode === 'function') {
      const speech = recognition = new mode();
      speech.lang = navigator.language;
      speech.continuous = true;
      speech.interimResults = true;
      speech.onstart = () => { if (!disposed) ready(120); };
      speech.onresult = event => {
        if (disposed) return;
        transcript = Array.from(event.results, result => result[0].transcript.trim()).join(' ');
        callbacks.dictation(transcript);
      };
      speech.onerror = event => finish(event.error === 'not-allowed' ? permission
        : 'Browser dictation stopped. Check your microphone or type your request.');
      speech.onend = () => finish();
      speech.start();
      return;
    }

    if (mode === 'voice') {
      const context = audio = new AudioContext();
      playback = new Playback(context, callbacks.speaking);
      await context.resume();
      if (disposed) return;
      await context.audioWorklet.addModule('/api/v1/live/microphone.js');
      if (disposed) return;
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: false },
      });
      if (disposed) return releaseAudio();
      const track = stream.getAudioTracks()[0];
      if (!track || track.readyState === 'ended') return finish('Microphone disconnected.');
      track.onended = () => finish('Microphone disconnected.');
    }

    const credential = await token();
    if (disposed) return;
    const ws = socket = new WebSocket(
      (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/v1/live',
    );
    ws.binaryType = 'arraybuffer';
    ws.onopen = () => {
      if (!disposed) ws.send(JSON.stringify({
        wid, token: credential, conversation: true, activity: true, side: side === 'supplier' ? side : undefined,
        audio_output: mode === 'text' ? false : undefined,
      }));
    };
    ws.onclose = event => finish(event.code === 1000 && listening ? '' : errors[event.code] || unavailable);
    ws.onmessage = event => {
      if (disposed) return;
      try {
        if (event.data instanceof ArrayBuffer) {
          if (listening && !finishing) playback?.play(event.data);
          return;
        }
        const message = JSON.parse(event.data);
        if (message.type === 'ready' && !listening) {
          if (audio && stream) capture(audio, stream, ws);
          ready(Number.isFinite(message.seconds) ? message.seconds : 240);
          return;
        }
        if (!listening) return;
        switch (message.type) {
          case 'assistant':
          case 'transcript':
            if (typeof message.text !== 'string' || typeof message.final !== 'boolean') break;
            // A fixed server redirect can replace the previous reply without
            // a separate interruption event. Its audio follows this caption.
            if (message.type === 'assistant' && message.redirect === true && message.final) playback?.interrupt();
            callbacks.caption(message);
            break;
          case 'interrupted':
            playback?.interrupt();
            callbacks.caption({ type: 'assistant', text: '', final: true });
            break;
          case 'activity':
            if (message.tool === 'explain_certification' && side !== 'supplier') break;
            if (['manager', 'safety', 'catalogue', 'listing', 'delivery', 'evidence', 'pricing'].includes(message.agent)
                && ['started', 'completed', 'failed', 'blocked'].includes(message.state)
                && typeof message.tool === 'string' && typeof message.label === 'string') callbacks.event(message);
            break;
          case 'certification_help':
            if (side === 'supplier' && !finishing && typeof message.summary === 'string' && message.summary.trim()
                && Array.isArray(message.sources) && message.sources.every(isCertificationSource)) {
              callbacks.event({type: 'certification_help', summary: message.summary, sources: message.sources});
            }
            break;
          case 'supplier_draft':
            if (side === 'supplier' && isListingSnapshot(message)) callbacks.event(message);
            break;
          case 'supplier_batch':
          case 'buyer_batch':
            // Stop drains the last turn, including drafts. A cancelled or
            // replaced connection is excluded by the disposed check above.
            if (message.type === side + '_batch' && isBatch(message)) callbacks.event(message);
            break;
          case 'review_offer':
            if (side !== 'buyer' || finishing || !message.offer_id || !message.run_id) return;
            // Desk must see an inactive session before it can open a review.
            finish();
            callbacks.event(message);
            break;
          case 'tool': {
            const supplierTool = ['fill_listing', 'fill_listings', 'explain_certification'].includes(message.name);
            if (typeof message.name !== 'string' || (side === 'supplier') !== supplierTool) break;
            if (message.state === 'started' || message.state === 'completed') callbacks.event(message);
            break;
          }
          case 'notice':
            if (typeof message.message === 'string') callbacks.event(message);
            break;
          case 'catalogue':
          case 'search_started':
          case 'search_result':
            if (side === 'buyer') callbacks.event(message);
            break;
        }
      } catch {
        finish(unavailable);
      }
    };
  }

  void start().catch(error => finish(error?.name === 'NotAllowedError' ? permission : unavailable));
  return { stop, send, mute, dispose, cancel: () => finish() };
}
