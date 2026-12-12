import { useEffect, useRef, useState } from 'react';
import BotMotion, { useReducedMotion, type Bot } from './BotMotion';
import { actors, duration, names, poses, title, type Signal } from './swarm';
import './swarm.css';

const points = { manager: [300, 117], supplier: [102, 264], evidence: [300, 264],
  alternatives: [498, 264], documents: [0, 0] };
const paths: [Bot,Bot][] = [['manager','supplier'],['manager','evidence'],['manager','alternatives'],
  ['supplier','evidence'],['evidence','alternatives']];
function cable([from, to]: [Bot,Bot]) {
  const [x,y] = points[from], [u,v] = points[to];
  if (x === u) return y < v ? "M300 117 C430 140 405 190 300 264" : "M300 264 C405 190 430 140 300 117";
  const bend = y === v ? y - 45 : Math.min(y,v) + 15;
  return 'M'+x+' '+y+' Q'+((x+u)/2)+' '+bend+' '+u+' '+v;
}
const icons = {
  expand: 'M4 9V4h5 M15 4h5v5 M20 15v5h-5 M9 20H4v-5',
  close: 'M5 5l14 14M19 5L5 19', play: 'M7 4l12 8-12 8Z',
  pause: 'M8 5v14M16 5v14', replay: 'M4 11a8 8 0 1 1 2 7M4 5v6h6',
  network: 'M12 7v4M5 16v-5h14v5 M3 16h4v4H3z M17 16h4v4h-4z M10 3h4v4h-4z',
  tool: 'M7 7l-5 5 5 5M17 7l5 5-5 5M14 4l-4 16',
};
function Mark({ name }: { name: keyof typeof icons }) {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={icons[name]}/></svg>;
}

function Theatre({ events, cursor, paused }: {events: Signal[]; cursor: number; paused: boolean}) {
  const { pair, action, finished, assigned, active } = poses(events, cursor);
  const event = events[cursor];
  const reduced = useReducedMotion();
  const network = useRef<SVGSVGElement>(null);
  useEffect(() => {
    if (paused) network.current?.pauseAnimations();
    else network.current?.unpauseAnimations();
  }, [paused, cursor]);
  const deploy = event?.type === 'task.planned';
  const prompt = deploy ? event.payload.summary : undefined;
  return <div className="sw-theatre" aria-hidden="true">
    <svg key={'network-'+cursor} ref={network} className="sw-wires" viewBox="0 0 600 326" fill="none">
      {[110,161,212,263,314].map(r => <ellipse key={r} cx="300" cy="205" rx={r} ry={r*.49}
        stroke="#9ce8e4" strokeOpacity=".095" strokeDasharray={r===212 ? '2 6' : ''}/>)}
      {paths.map(link => <path key={link.join()} d={cable(link)} stroke="#8dd9d7" strokeOpacity=".32"
        strokeWidth="1.5" strokeDasharray="4 6"/>)}
      {pair && <g key={cursor} className="sw-transfer">
        <path d={cable(pair)} stroke="currentColor" strokeWidth="9" opacity=".13"/>
        <path d={cable(pair)} stroke="currentColor" strokeWidth="2.4"/>
        {!reduced && [0,1,2,3].map(i => <circle key={i} r={i?4-i*.7:5} fill={i?'currentColor':'white'}>
          <animateMotion begin={String(i*.042)+'s'}
            dur="0.88s" repeatCount="indefinite" path={cable(pair)} />
        </circle>)}
      </g>}
    </svg>
    {prompt && <div key={'brief-'+cursor} className="sw-brief">{prompt}</div>}
    {event?.payload.tool_name && <div className="sw-device">
      <Mark name="tool"/><code>{event.payload.tool_name}</code>
      {event.type === 'tool.completed' && ' ✓'}
    </div>}
    {actors.map(bot => {
      const [x,y] = points[bot];
      const focus = pair ? pair.includes(bot) : bot === event?.agent;
      const working = active.has(bot);
      const dormant = event && !assigned.has(bot) && !working && !finished.has(bot) && bot !== 'manager';
      const entering = deploy && event.agent === bot;
      return <div key={bot} className={'sw-bot sw-'+bot+(focus?' sw-on':'')+(assigned.has(bot)?' sw-assigned':'')+
        (entering?' sw-enter':'')+(dormant && !focus?' sw-dormant':'')}
        style={{left: x/6+'%', top:y/3.26+'%'}}>
        <div className="sw-pad" />
        <BotMotion role={bot} cue={action(bot) === 'work' ? 0 : cursor}
          action={!event && bot === 'manager' ? 'report' : action(bot)} paused={paused} className="sw-actor"/>
        <div className="sw-name">
          {finished.has(bot) ? <b>✓</b> : working || assigned.has(bot) ? <i/> : null}{names[bot]}
        </div>
      </div>;
    })}
  </div>;
}

type Props = { events: Signal[]; sample?: boolean; running?: boolean; complete?: boolean;
  onStep?: (index: number) => void };
export default function SwarmStage({events, sample, running, complete, onStep}: Props) {
  const reduced = useReducedMotion();
  const [index, setIndex] = useState(sample ? -1 : 0);
  const [paused, setPaused] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [manual, setManual] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const opener = useRef<HTMLButtonElement>(null);
  const last = events.length - 1;
  const cursor = reduced && !manual && !sample ? last : Math.min(index, last);
  const e = events[cursor];
  const waiting = sample && cursor === -1;
  const terminal = events.some(step => step.type === 'run.failed' || step.type === 'run.completed');
  const ended = !waiting && cursor === last && (!!sample || terminal || (!running && !!e));
  const lagging = !sample && cursor < last;
  const playing = !paused && !waiting && !ended;
  const caption = e?.payload.summary;
  useEffect(() => { onStep?.(cursor); }, [onStep, cursor]);
  const hasNext = cursor < last;
  useEffect(() => {
    if (!playing || !hasNext || !e) return;
    const timer = window.setTimeout(() => setIndex(cursor + 1), duration(e));
    return () => window.clearTimeout(timer);
  }, [playing, cursor, hasNext, e]);
  useEffect(() => {
    if (expanded) dialog.current?.showModal();
    else if (dialog.current?.open) {
      dialog.current.close();
      opener.current?.focus();
    }
  }, [expanded]);
  function toggle() {
    setManual(true);
    if (waiting || ended) {
      setIndex(0);
      setPaused(false);
    } else {
      setIndex(cursor);
      setPaused(!paused);
    }
  }
  const mode = sample ? 'Sample search' : !events.length ? (running?'Connecting':'Ready') :
    paused && !ended ? 'Paused' : lagging ? (complete || terminal?'Replay':'Playback') :
      terminal ? events[last].type === 'run.completed' ? 'Complete' : 'Stopped' :
        running ? 'Live' : 'Last update';
  const button = waiting ? 'Play sample' : ended ? 'Replay' : paused ? 'Resume' : 'Pause';
  const pane = <div className={'sw-stage'+(paused?' sw-paused':'')} data-testid="swarm-stage">
    <div className="sw-head">
      <div><Mark name="network"/>Sourcing team</div>
      <span>{mode}</span>
      <button type="button" ref={expanded ? undefined : opener} aria-label={expanded?'Close expanded view':'Expand agent view'}
        onClick={()=>setExpanded(!expanded)}><Mark name={expanded?'close':'expand'}/></button>
    </div>
    <Theatre events={events} cursor={cursor} paused={paused && !ended}/>
    <div className="sw-caption">
      <div className="sw-label">
        {e ? title(e) : sample ? 'Watch a sample search' : running ? 'Preparing your search' : 'Ready for your request'}
        {e?.payload.tool_name && <code>{e.payload.tool_name}</code>}
      </div>
      <div className="sw-summary" aria-live={sample ? 'polite' : 'off'}>{caption || (sample ? 'Follow a steel cable request from the supplier catalogue to a checked offer.' :
        running ? 'Waiting for the first update…' : 'The manager will assign checks for stock, evidence and pricing.')}</div>
    </div>
    {events.length > 0 && <div className="sw-controls">
      <button type="button" onClick={toggle} aria-label={button} data-testid="swarm-play">
        <Mark name={ended?'replay':playing?'pause':'play'}/>{button}</button>
      <input aria-label="Agent activity step" type="range" min={0} max={Math.max(1,last)} disabled={last<1}
        value={Math.max(0,cursor)} aria-valuetext={e?title(e)+' — '+caption:'Start'}
        style={{backgroundSize:(cursor > 0?cursor/last*100:0)+'% 100%'}}
        onChange={ev=>{ setManual(true); setPaused(true); setIndex(ev.target.valueAsNumber); }}/>
      <span>{cursor+1} / {events.length}</span>
      {lagging && <button type="button" onClick={()=>{setIndex(last); setManual(false); setPaused(false);}}>Latest</button>}
    </div>}
  </div>;
  return <div className="sw-shell">
    {!expanded ? pane : <div className="sw-placeholder">Agent view expanded</div>}
    <dialog ref={dialog} aria-label="Expanded sourcing team" className="sw-dialog"
      onCancel={ev=>{ev.preventDefault();setExpanded(false);}}>{expanded && pane}</dialog>
  </div>;
}
