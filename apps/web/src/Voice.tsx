import { useEffect, useRef, useState } from 'react';
import { token, type Session } from './api';
import { speechDraft, type SpeechDraft } from './buyerSpeech';
import './voice.css';

type Props = { session: Session; unit: string; onApply: (draft: SpeechDraft, original: string) => void };
type Phase = 'idle' | 'starting' | 'listening' | 'finishing';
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
type Recognizer = new () => Recognition;

class Playback {
  private sources = new Set<AudioBufferSourceNode>();
  private next = 0;
  constructor(private audio: AudioContext) {}

  play(bytes: ArrayBuffer) {
    const pcm = new DataView(bytes);
    const buffer = this.audio.createBuffer(1, pcm.byteLength / 2, 24000);
    const samples = buffer.getChannelData(0);
    for (let i = 0; i < samples.length; i++) samples[i] = pcm.getInt16(2 * i, true) / 32768;
    const source = this.audio.createBufferSource();
    source.buffer = buffer;
    source.connect(this.audio.destination);
    source.onended = () => this.sources.delete(source);
    this.sources.add(source);
    const when = Math.max(this.audio.currentTime, this.next);
    source.start(when);
    this.next = when + buffer.duration;
  }

  interrupt() {
    for (const source of this.sources) source.stop();
    this.sources.clear();
    this.next = 0;
  }
}

const unavailable = 'Live voice is unavailable. You can still type your request.';
const permission = 'Allow microphone access to dictate, or type your request.';
const errors: Record<number, string> = {
  4401: 'Sign in again to use live voice.',
  4403: 'Live voice requires buyer access.',
  4408: 'The voice session timed out.',
  4429: 'Voice limit reached. Try again later.',
};

// Keep capture and all delayed callbacks private to a single recording.
function record(
  wid: string, Browser: Recognizer | undefined, phase: (value: Phase) => void,
  update: (text: string) => void, done: (error: string) => void,
) {
  let audio: AudioContext | undefined;
  let playback: Playback | undefined;
  let stream: MediaStream | undefined;
  let mic: AudioWorkletNode | undefined;
  let socket: WebSocket | undefined;
  let recognition: Recognition | undefined;
  let listening = false;
  let finishing = false;
  let disposed = false;
  let transcript = '';
  let timer = window.setTimeout(() => finish('Voice took too long to start. Please retry.'), 25000);

  function releaseAudio() {
    stream?.getTracks().forEach(track => track.stop());
    stream = undefined;
    mic?.port.close();
    mic?.disconnect();
    mic = undefined;
    playback?.interrupt();
    playback = undefined;
    void audio?.close();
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
    done(error || (listening && !transcript.trim() ? 'No speech detected. Please try again.' : ''));
  }

  function stop() {
    if (disposed || finishing) return;
    if (!listening) return finish();
    finishing = true;
    releaseAudio();
    phase('finishing');
    window.clearTimeout(timer);
    timer = window.setTimeout(() => finish('Check the last few words of your transcript.'), 4000);
    try {
      if (recognition) recognition.stop();
      else if (socket?.readyState === WebSocket.OPEN) socket.send('stop');
      else finish(unavailable);
    } catch {
      finish(unavailable);
    }
  }

  function ready(seconds: number) {
    listening = true;
    phase('listening');
    window.clearTimeout(timer);
    timer = window.setTimeout(stop, (seconds - 5) * 1000);
  }

  async function start() {
    if (Browser) {
      const speech = recognition = new Browser();
      speech.lang = navigator.language;
      speech.continuous = true;
      speech.interimResults = true;
      speech.onstart = () => { if (!disposed) ready(120); };
      speech.onresult = event => {
        if (disposed) return;
        transcript = Array.from(event.results, result => result[0].transcript.trim()).join(' ');
        update(transcript);
      };
      speech.onerror = event => finish(event.error === 'not-allowed' ? permission
        : 'Browser dictation stopped. Check your microphone or type your request.');
      speech.onend = () => finish();
      speech.start();
      return;
    }

    const context = audio = new AudioContext();
    playback = new Playback(context);
    await context.resume();
    if (disposed) return;
    await context.audioWorklet.addModule('/api/v1/live/microphone.js');
    if (disposed) return;
    stream = await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true },
    });
    // A permission dialog can outlive the panel or the startup timeout.
    if (disposed) return releaseAudio();
    stream.getAudioTracks()[0].onended = () => finish('Microphone disconnected.');
    const credential = await token();
    if (disposed) return;
    const ws = socket = new WebSocket(
      (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws/v1/live',
    );
    ws.binaryType = 'arraybuffer';
    ws.onopen = () => {
      if (!disposed) ws.send(JSON.stringify({ wid, token: credential }));
    };
    ws.onclose = event => finish(finishing && event.code === 1000 ? '' : errors[event.code] || unavailable);
    ws.onmessage = event => {
      if (disposed) return;
      try {
        if (event.data instanceof ArrayBuffer) {
          if (!finishing) playback?.play(event.data);
          return;
        }
        const message = JSON.parse(event.data);
        if (message.type === 'ready' && !listening && stream) {
          mic = new AudioWorkletNode(context, 'buyer-mic', { channelCount: 1, channelCountMode: 'explicit' });
          mic.onprocessorerror = () => finish(unavailable);
          mic.port.onmessage = frame => {
            if (disposed || finishing || ws.readyState !== WebSocket.OPEN) return;
            if (ws.bufferedAmount > 32000) return finish('Connection is too slow for live voice.');
            ws.send(frame.data);
          };
          // The processor writes only to its message port. Its audio output is silent.
          context.createMediaStreamSource(stream).connect(mic).connect(context.destination);
          ready(message.seconds);
        } else if (message.type === 'interrupted') {
          playback?.interrupt();
        } else if (message.type === 'transcript') {
          transcript += message.text + (message.final ? ' ' : '');
          update(transcript);
        }
      } catch {
        finish(unavailable);
      }
    };
  }

  // Let the caller register cleanup even if a browser API fails synchronously.
  void start().catch(error => finish(error.name === 'NotAllowedError' ? permission : unavailable));
  return { stop, dispose, cancel: () => finish() };
}

export default function Voice(props: Props) {
  const { session } = props;
  if (!session.roles.includes('buyer')) return null;
  return <Dictation key={JSON.stringify([session.uid, session.workspace_id, session.voice])} {...props} />;
}

function Dictation({ session, unit, onApply }: Props) {
  const active = useRef<ReturnType<typeof record> | null>(null);
  const [phase, setPhase] = useState<Phase>('idle');
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState('');
  const speech = window as Window & { SpeechRecognition?: Recognizer; webkitSpeechRecognition?: Recognizer };
  const Browser = speech.SpeechRecognition ?? speech.webkitSpeechRecognition;
  const live = session.voice && window.isSecureContext && !!navigator.mediaDevices?.getUserMedia
    && !!window.AudioWorkletNode && !!window.AudioContext;
  const idle = phase === 'idle';
  const reviewing = text !== null;
  const fallback = Browser && (!live || !!error);

  useEffect(() => {
    const cancel = () => active.current?.cancel();
    const hidden = () => { if (document.hidden) cancel(); };
    window.addEventListener('pagehide', cancel);
    document.addEventListener('visibilitychange', hidden);
    return () => {
      window.removeEventListener('pagehide', cancel);
      document.removeEventListener('visibilitychange', hidden);
      active.current?.dispose();
    };
  }, []);

  function begin(browser?: Recognizer) {
    if (active.current) return;
    setPhase('starting');
    setError('');
    active.current = record(session.workspace_id, browser, setPhase, setText, message => {
      active.current = null;
      setPhase('idle');
      setText(value => value?.trim() || null);
      setError(message);
    });
  }

  function discard() {
    setText(null);
    setError('');
  }

  const status = {
    idle: error || (reviewing ? 'Review the transcript before using it.' : live
      ? 'Speak to Gemini Live. You can interrupt at any time.' : Browser ? '' : 'Dictation unavailable on this device.'),
    starting: 'Connecting to your microphone…',
    listening: 'Listening… Stop to review your words.',
    finishing: 'Microphone off. Finishing transcript…',
  };

  return <div className="sv-voice">
    <div className="sv-voice-row">
      {idle && !reviewing && live && <button type="button" onClick={() => begin()}>
        <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none"
          stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
          <rect x="9" y="2" width="6" height="13" rx="3" />
          <path d="M5 11a7 7 0 0 0 14 0M12 18v4m-3 0h6" />
        </svg>Start voice
      </button>}
      {!idle && <button type="button" className="sv-voice-stop" disabled={phase === 'finishing'}
        onClick={() => active.current?.stop()}>{phase === 'starting' ? 'Cancel' : 'Stop'}</button>}
      <span role="status">{status[phase]}</span>
    </div>
    {idle && !reviewing && fallback && <div className="sv-voice-row">
      <button type="button" onClick={() => begin(Browser)}>Use browser dictation</button>
      <span>Your browser may send audio to its speech service.</span>
    </div>}
    {!idle && phase !== 'starting' && <div className="sv-voice-review">
      <label>Voice transcript
        <textarea rows={3} readOnly value={text ?? ''}
          placeholder="Your words will appear here…" />
      </label>
    </div>}
    {idle && reviewing && <SpeechReview original={text} unit={unit} onApply={onApply} discard={discard} />}
  </div>;
}

function SpeechReview({ original, unit, onApply, discard }: {
  original: string; unit: string; onApply: Props['onApply']; discard: () => void;
}) {
  const [suggestion] = useState(() => speechDraft(original));
  const [draft, setDraft] = useState(suggestion);
  const structured = suggestion.product !== original || !!suggestion.quantity;
  const field = (key: keyof SpeechDraft) => ({
    value: draft[key],
    onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setDraft({ ...draft, [key]: event.target.value }),
  });
  const tooLong = draft.product.trim().length > 500;
  const badQuantity = draft.quantity && (!/^\d+(\.\d+)?$/.test(draft.quantity) ||
    !/[1-9]/.test(draft.quantity) || draft.quantity.length > 32);
  return <div className="sv-voice-review" onKeyDown={e => {
    if (e.key === 'Enter' && e.target instanceof HTMLInputElement) e.preventDefault();
  }}>
    {(structured || draft.product !== original) && <div>
      <strong>Original transcript</strong>
      <p className="sv-original">{original}</p>
    </div>}
    {structured && <p>Check the suggested fields against your words. Blank fields keep the values on your request.</p>}
    <label>{structured ? 'Suggested product and specifications' : 'Voice transcript'}
      <textarea rows={2} {...field('product')} />
    </label>
    {structured && <div className="sv-voice-fields">
      <label>Suggested quantity<input inputMode="decimal" maxLength={32} {...field('quantity')} /></label>
      <label>Suggested unit<input maxLength={40} placeholder={unit ? 'Keep ' + unit : 'Enter unit'} {...field('unit')} /></label>
      <label>Suggested destination<input maxLength={300} {...field('destination')} /></label>
      <label>Suggested deadline (UTC)<input type="date" {...field('deadline')} /></label>
    </div>}
    {tooLong && <span role="alert">Shorten the description to 500 characters or fewer.</span>}
    {badQuantity && <span role="alert">Check the quantity or leave it blank.</span>}
    {draft.destination.length > 300 && <span role="alert">Shorten the destination to 300 characters or fewer.</span>}
    <div className="sv-voice-row">
      <button type="button" className="sv-voice-use"
        disabled={!draft.product.trim() || !!badQuantity || draft.destination.length > 300 || (structured && tooLong)}
        onClick={() => { onApply({ ...draft, product: draft.product.trim() }, original); discard(); }}>
        {structured ? 'Apply reviewed fields' : 'Use as description'}
      </button>
      <button type="button" onClick={discard}>Discard</button>
      {!structured && <span>This replaces the description above.</span>}
    </div>
  </div>;
}
