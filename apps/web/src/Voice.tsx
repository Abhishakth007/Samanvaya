import { useId, useLayoutEffect, useRef, useState } from 'react';
import VoiceTeam, { addActivity, emptyActivity } from './VoiceTeam';
import CertificationHelp, { type CertificationSource } from './CertificationHelp';
import type { Session } from './api';
import type { Offer, Proposal } from './Buyer';
import type { Requirement } from './buyerRequest';
import { speechDraft, type SpeechDraft } from './buyerSpeech';
import { appendCaption, startVoice, type BasketField, type Caption, type ListingField, type Mode, type Phase,
  type Recognizer } from './voiceSession';
import './voice.css';

export type CatalogueMatch = Pick<Offer, 'supplier_name' | 'product_name' | 'unit' | 'quantity' |
  'price_minor' | 'currency' | 'lead_days' | 'profile_id' | 'source_revision' | 'marketplace' |
  'delivery_route' | 'delivery_status' | 'delivery_days'> & {
  attributes?: Offer['attributes'];
  offer_id?: string;
  evidence_count: number;
};

export type LiveActivity = {
  type: 'activity';
  agent: 'manager' | 'safety' | 'catalogue' | 'listing' | 'delivery' | 'evidence' | 'pricing';
  tool: string;
  state: 'started' | 'completed' | 'blocked' | 'failed';
  label: string;
};

export type ConversationEvent =
  | { type: 'tool'; name: string; state: 'started' | 'completed' }
  | { type: 'catalogue'; product: string; offers: CatalogueMatch[]; summary: string }
  | { type: 'search_started'; run_id: string; requirement: Requirement }
  | { type: 'search_result'; requirement: Requirement; proposal: Proposal; summary: string }
  | { type: 'review_offer'; offer_id: string; run_id: string }
  | { type: 'notice'; message: string };

export type SupplierDraftEvent = {
  type: 'supplier_draft';
  fields: Partial<Record<ListingField, string>>;
  missing: string[];
  summary: string;
};

export type CertificationHelpEvent = {
  type: 'certification_help';
  summary: string;
  sources: CertificationSource[];
};

export type SupplierBatchEvent = {
  type: 'supplier_batch';
  rows: (Omit<SupplierDraftEvent, 'type'> & { invalid?: string[] })[];
  summary: string;
};

export type BuyerBatchEvent = {
  type: 'buyer_batch';
  items: (Partial<Record<BasketField, string>> & { required_evidence?: string[] })[];
  summary: string;
};

type SharedProps = {
  session: Session;
  onActive: (active: boolean) => void;
  disabled?: boolean;
};
type Props = SharedProps & {
  unit: string;
  onApply: (draft: SpeechDraft, original: string) => void;
  onEvent: (event: ConversationEvent) => void;
  onBuyerBatch?: (event: BuyerBatchEvent) => void;
};
type SupplierProps = SharedProps & {
  onDraft: (event: SupplierDraftEvent) => void;
  onSupplierBatch?: (event: SupplierBatchEvent) => void;
};

function conversationKey(session: Session) {
  return JSON.stringify([session.uid, session.workspace_id, session.voice, session.supplier_ids]);
}

export default function Voice(props: Props) {
  const { session } = props;
  if (!session.roles.includes('buyer')) return null;
  return <Conversation key={conversationKey(session)} {...props} />;
}

export function SupplierVoice(props: SupplierProps) {
  const { session } = props;
  if (!session.roles.includes('supplier') || !session.supplier_ids.length || !session.voice) return null;
  return <Conversation key={conversationKey(session)} {...props} />;
}

type Tool = Extract<ConversationEvent, { type: 'tool' }>;
function toolLabel({ name, state }: Tool) {
  const running = state === 'started';
  switch (name) {
    case 'lookup_catalogue': return running ? 'Checking the supplier catalogue…' : 'Catalogue checked';
    case 'search_offers': return running ? 'Searching supplier offers…' : 'Offer search finished';
    case 'prepare_basket': return running ? 'Preparing product requests…' : 'Request check finished';
    case 'review_offer': return running ? 'Preparing offer review…' : 'Review check finished';
    case 'fill_listing': return running ? 'Filling in listing details…' : 'Listing check finished';
    case 'fill_listings': return running ? 'Checking listing drafts…' : 'Draft checks finished';
    case 'explain_certification': return running ? 'Finding certification guidance…' : 'Guidance check finished';
    default: return name.replaceAll('_', ' ') + (running ? ' in progress…' : ' finished');
  }
}

const liveStates = {
  listening: { label: 'Listening', icon: 'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0zM5 11v1a7 7 0 0 0 14 0v-1M12 19v3' },
  speaking: { label: 'Manager speaking', icon: 'M3 9h4l5-4v14l-5-4H3zM16 9a5 5 0 0 1 0 6M19 6a9 9 0 0 1 0 12' },
  checking: { label: 'Checking details', icon: 'M17 17l4 4M19 11a8 8 0 1 1-16 0 8 8 0 1 1 16 0M8 11l2 2 4-4' },
  muted: { label: 'Mic muted', icon: 'M3 3l18 18M9 9v3a3 3 0 0 0 5 2M15 10V5a3 3 0 0 0-6-1M5 11v1a7 7 0 0 0 12 5M19 11v1M12 19v3' },
  text: { label: 'Text chat', icon: 'M3 4h18v13H9l-6 4zM7 9h10M7 13h6' },
};

// Playback and checks can overlap. Keep the microphone state visible during both.
export function LiveStatus({ mode, muted, speaking, checking }: {
  mode: 'voice' | 'text'; muted: boolean; speaking: boolean; checking: boolean;
}) {
  const text = mode === 'text';
  const state = !text && speaking ? 'speaking' : checking ? 'checking'
    : text ? 'text' : muted ? 'muted' : 'listening';
  const { label, icon } = liveStates[state];
  return <div className="sv-live" data-state={state}>
    <svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none"
      stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d={icon} />
    </svg>
    <strong>{label}</strong>
    {state !== 'muted' && <span data-mic={text || muted ? 'off' : 'on'}>
      {text ? 'Mic off' : muted ? 'Mic muted' : 'Mic on'}
    </span>}
  </div>;
}

function Transcript({ lines }: { lines: Caption[] }) {
  const log = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  function scrollToLatest() {
    if (follow.current && log.current) log.current.scrollTop = log.current.scrollHeight;
  }
  useLayoutEffect(scrollToLatest, [lines]);
  useLayoutEffect(() => {
    window.addEventListener('resize', scrollToLatest);
    return () => window.removeEventListener('resize', scrollToLatest);
  }, []);

  return <div className="sv-log" ref={log} role="log" aria-label="Conversation transcript" tabIndex={0}
    onScroll={e => {
      const node = e.currentTarget;
      follow.current = node.scrollHeight - node.scrollTop - node.clientHeight < 32;
    }}>
    {lines.map((line, index) => <div key={index} className="sv-line" data-speaker={line.type}
      aria-busy={!line.final}>
      <strong>{line.type === 'assistant' ? 'Manager' : 'You'}</strong>
      <div dir="auto">{line.text}</div>
    </div>)}
  </div>;
}

function Conversation(props: Props | SupplierProps) {
  const { session, disabled } = props;
  const supplier = 'onDraft' in props;
  const hintId = useId();
  const active = useRef<ReturnType<typeof startVoice> | null>(null);
  const latest = useRef(props);
  const [phase, setPhase] = useState<Phase>('idle');
  const [mode, setMode] = useState<'voice' | 'text' | 'dictation'>('voice');
  const [muted, setMuted] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [lines, setLines] = useState<Caption[]>([]);
  const [help, setHelp] = useState<CertificationHelpEvent>();
  const [tool, setTool] = useState<Tool | null>(null);
  const [activity, setActivity] = useState(emptyActivity);
  const [notice, setNotice] = useState('');
  const [message, setMessage] = useState('');
  const [dictation, setDictation] = useState('');
  const [error, setError] = useState('');
  const speech = window as Window & { SpeechRecognition?: Recognizer; webkitSpeechRecognition?: Recognizer };
  const Browser = speech.SpeechRecognition ?? speech.webkitSpeechRecognition;
  const chat = session.voice && !!window.WebSocket;
  const live = chat && window.isSecureContext && !!navigator.mediaDevices?.getUserMedia
    && !!window.AudioWorkletNode && !!window.AudioContext;
  const idle = phase === 'idle';
  const ready = phase === 'listening';
  const reviewing = idle && !!dictation.trim();
  const fallback = !supplier && Browser && (!live || !!error);
  const composer = chat && !reviewing && (idle || mode !== 'dictation');
  const checking = tool?.state === 'started' || activity.pending.length > 0;
  const hint = idle && live ? 'Speak or type. You can switch languages anytime.'
    : idle || (ready && mode === 'text') ? 'Type in your preferred language.'
    : !ready ? ''
    : muted ? 'Send a message to interrupt, or unmute to speak.'
    : 'Speak or send a message to interrupt. Switch languages anytime.';

  // Desk changes handlers as runs progress. Keep the same socket across those renders.
  useLayoutEffect(() => {
    latest.current = props;
    if (disabled) active.current?.cancel();
  });
  useLayoutEffect(() => {
    const cancel = () => active.current?.cancel();
    const hidden = () => { if (document.hidden) cancel(); };
    window.addEventListener('pagehide', cancel);
    document.addEventListener('visibilitychange', hidden);
    return () => {
      window.removeEventListener('pagehide', cancel);
      document.removeEventListener('visibilitychange', hidden);
      if (active.current) {
        active.current.dispose();
        active.current = null;
        latest.current.onActive(false);
      }
    };
  }, []);

  function clearTranscript() {
    setLines([]);
    setActivity(emptyActivity);
    setHelp(undefined);
  }

  function begin(input: Mode) {
    if (disabled || active.current) return;
    setMode(typeof input === 'function' ? 'dictation' : input);
    setPhase('starting');
    setError('');
    setNotice('');
    setMuted(false);
    setTool(null);
    setDictation('');
    clearTranscript();
    latest.current.onActive(true);
    active.current = startVoice(session.workspace_id, input, {
      phase(value) {
        setPhase(value);
        if (value === 'listening' && input === 'text' && active.current?.send(message)) setMessage('');
      },
      caption(delta) {
        setLines(current => appendCaption(current, delta));
        if (delta.type !== 'assistant' && delta.text) setNotice('');
      },
      speaking: setSpeaking,
      dictation: setDictation,
      event(event) {
        if (event.type === 'certification_help') {
          if (supplier) setHelp(event);
          return;
        }
        if (event.type === 'activity') {
          setActivity(current => addActivity(current, event));
          return;
        }
        if (event.type === 'tool') {
          setTool(event);
          // A cancelled tool can close without terminal specialist updates.
          if (event.state === 'completed') setActivity(current => ({
            ...current, pending: current.pending.filter(call => call.tool !== event.name),
          }));
        }
        if (event.type === 'notice') setNotice(event.message);
        const handlers = latest.current;
        if ('onDraft' in handlers) {
          if (event.type === 'supplier_draft') handlers.onDraft(event);
          if (event.type === 'supplier_batch') handlers.onSupplierBatch?.(event);
        } else if (event.type === 'buyer_batch') {
          handlers.onBuyerBatch?.(event);
        } else if (event.type !== 'supplier_draft' && event.type !== 'supplier_batch') {
          handlers.onEvent(event);
        }
      },
      done(problem) {
        active.current = null;
        setPhase('idle');
        setSpeaking(false);
        setTool(null);
        setError(problem);
        latest.current.onActive(false);
      },
    }, supplier ? 'supplier' : 'buyer');
  }

  function send() {
    if (disabled || !message.trim()) return;
    if (idle) begin('text');
    else if (active.current?.send(message)) setMessage('');
  }

  const heading = supplier ? (props.onSupplierBatch ? 'Draft listings' : 'Draft a listing')
    : chat ? 'Sourcing Manager' : 'Voice input';
  const status = {
    idle: reviewing ? 'Review your words before applying them.' : lines.length || activity.history.length || help
      ? 'Conversation ended. Start a new one to continue.' : chat
        ? supplier ? 'What do you sell, and which city, state and country do you ship from?'
          : 'What do you need, where should it arrive and by when?'
        : fallback ? 'Dictate details for the manual request.' : 'Voice unavailable. Use the form.',
    starting: mode === 'text' ? 'Connecting to the Manager…' : 'Connecting to your microphone…',
    listening: 'Listening… Stop to review.',
    finishing: mode === 'text' ? 'Ending chat…' : 'Microphone off. Finishing transcript…',
  };

  return <section className={supplier ? 'sv-voice sv-listing' : 'by-panel sv-voice'} aria-label={heading}>
    <div className="sv-voice-row sv-header">
      <div>
        {supplier ? <h3>{heading}</h3> : <h2>{heading}</h2>}
        {supplier && <span className="sv-workspace">Workspace · {session.workspace_name || session.workspace_id}</span>}
      </div>
      {idle && !reviewing && live && <button type="button" className="sv-voice-use" disabled={disabled}
        aria-describedby={hintId}
        onClick={() => begin('voice')}>
        <svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none"
          stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
          <rect x="9" y="2" width="6" height="13" rx="3" />
          <path d="M5 11a7 7 0 0 0 14 0M12 18v4m-3 0h6" />
        </svg>Start voice
      </button>}
      {!idle && <div className="sv-voice-row">
        {ready && mode === 'voice' && <button type="button" onClick={() => {
          active.current?.mute(!muted);
          setMuted(!muted);
        }}>{muted ? 'Unmute' : 'Mute'}</button>}
        <button type="button" className="sv-voice-stop" disabled={phase === 'finishing'}
          onClick={() => active.current?.stop()}>{phase === 'starting' ? 'Cancel' : 'Stop'}</button>
      </div>}
    </div>
    <div className="sv-turn">
      <div role="status" aria-atomic="true" className="sv-status">
        {ready && mode !== 'dictation'
          ? <LiveStatus mode={mode} muted={muted} speaking={speaking} checking={checking} />
          : status[phase]}
      </div>
      {composer && hint && <div className="sv-hint" id={hintId}>{hint}</div>}
    </div>
    {lines.length > 0 && <Transcript lines={lines} />}
    {(error || notice) && <div role="alert">{error || notice}</div>}
    {composer && <div className="sv-composer">
      <textarea aria-label="Message the Manager" rows={2} maxLength={1000} value={message}
        aria-describedby={hint ? hintId : undefined} dir="auto" enterKeyHint="send"
        placeholder={!idle ? 'Type a follow-up or correction…' : supplier
          ? 'Delivery days locally, across states or abroad…'
          : 'Quantity, destination and delivery date…'}
        readOnly={!idle && !ready} disabled={disabled} onChange={e => setMessage(e.target.value)}
        onKeyDown={e => {
          if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            e.stopPropagation();
            send();
          }
        }} />
      {message.length >= 900 && <span>{message.length}/1000</span>}
      <button type="button" onClick={send} className="sv-voice-use"
        disabled={disabled || (!ready && !idle) || !message.trim()}>Send</button>
    </div>}
    {tool && (tool.state === 'started' || !activity.history.length) &&
      <div className="sv-tool" role="status" data-state={tool.state}>{toolLabel(tool)}</div>}
    {composer &&
      <VoiceTeam key={activity.history.length ? 'events' : 'standby'} activity={activity} ended={idle} supplier={supplier} />}
    {supplier && help && <CertificationHelp help={help} />}
    {idle && (lines.length > 0 || activity.history.length > 0 || help) &&
      <button type="button" className="sv-clear" onClick={clearTranscript}>
        {lines.length || help ? 'Clear transcript' : 'Clear activity'}
      </button>}
    {supplier && <small>{props.onSupplierBatch
      ? 'Describe up to 12 products. Review and select which drafts to publish.'
      : 'You can edit the draft before you review and publish it.'}</small>}
    {!supplier && chat && props.onBuyerBatch &&
      <small>Describe up to 12 products. Review each supplier’s unsent quote request separately.</small>}
    {idle && !reviewing && fallback && <div className="sv-voice-row">
      <button type="button" disabled={disabled} onClick={() => begin(Browser)}>Use browser dictation</button>
      <span>Your browser may send audio to its speech service.</span>
    </div>}
    {!idle && mode === 'dictation' && phase !== 'starting' && <div className="sv-voice-review">
      <label>Voice transcript
        <textarea rows={3} readOnly value={dictation} placeholder="Your words will appear here…" />
      </label>
    </div>}
    {reviewing && !supplier && <fieldset disabled={disabled}>
      <SpeechReview original={dictation.trim()} unit={props.unit} onApply={props.onApply}
        discard={() => { setDictation(''); setError(''); }} />
    </fieldset>}
  </section>;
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
      {!structured && <span>This replaces the manual request description.</span>}
    </div>
  </div>;
}
