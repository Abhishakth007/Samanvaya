import { memo, useState } from 'react';
import BotMotion, { type Bot } from './BotMotion';
import type { LiveActivity } from './Voice';

type Agent = LiveActivity['agent'];
const agents: Record<Agent, { name: string; bot: Bot }> = {
  manager: { name: 'Manager', bot: 'manager' },
  catalogue: { name: 'Catalogue', bot: 'supplier' },
  listing: { name: 'Listing', bot: 'documents' },
  delivery: { name: 'Delivery', bot: 'alternatives' },
  safety: { name: 'Safety', bot: 'evidence' },
  evidence: { name: 'Evidence', bot: 'documents' },
  pricing: { name: 'Pricing', bot: 'supplier' },
};

type Update = LiveActivity & { sequence: number };
type Activity = { history: Update[]; pending: Update[] };
export const emptyActivity: Activity = { history: [], pending: [] };

// Retain open calls independently of the most recent 40 public updates. Without
// call IDs, each terminal event closes one matching start in arrival order.
export function addActivity({ history, pending }: Activity, event: LiveActivity): Activity {
  const update = { ...event, sequence: (history[0]?.sequence ?? 0) + 1 };
  const next = pending.slice();
  if (event.state === 'started') next.push(update);
  else {
    const match = next.findIndex(call => call.agent === event.agent && call.tool === event.tool);
    if (match >= 0) next.splice(match, 1);
  }
  return { history: [update, ...history.slice(0, 39)], pending: next };
}

const states = { started: 'Started', completed: 'Completed', blocked: 'Blocked', failed: 'Failed' };

function Command({ update, current = false }: { update: Update; current?: boolean }) {
  const { agent, tool, state, label } = update;
  return <div className="sv-command" data-state={state}>
    <div className="sv-command-line">
      <b>{agents[agent].name}</b>
      <span>{current && state === 'started' ? 'Running' : states[state]}</span>
      {tool && <code dir="ltr">{tool}</code>}
    </div>
    <div dir="auto">{label}</div>
  </div>;
}

function Actor({ update, working, report }: { update: Update; working: boolean; report: boolean }) {
  const { name, bot } = agents[update.agent];
  return <div className="sv-actor" data-working={working} data-state={update.state}
    title={name + ' · ' + states[update.state] + ' · ' + update.label}>
    {working || report
      ? <BotMotion role={bot} action={working ? 'work' : 'report'} cue={working ? 0 : update.sequence} />
      : <img src={'/bots/' + bot + '.png'} alt="" />}
    {name}
  </div>;
}

// Several specialist updates can arrive in a single render. Keep their last
// reported states together, in dispatch order, until a new assignment arrives.
function assignment(history: Update[]) {
  const group: Update[] = [];
  for (const update of history) {
    if (update.tool !== history[0].tool) break;
    group.push(update);
    if (update.agent === 'manager' && update.state === 'started') break;
  }
  const team = new Map<Agent, Update>();
  for (const update of group.reverse()) team.set(update.agent, update);
  return [...team.values()];
}

export default memo(function VoiceTeam({ activity, ended, supplier }: {
  activity: Activity; ended: boolean; supplier: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const { history, pending } = activity;
  const latest = history[0];
  if (!latest) return <div className="sv-team sv-standby">
    <div className="sv-portraits" aria-hidden="true">
      {['evidence', 'manager', supplier ? 'documents' : 'supplier'].map(bot =>
        <img key={bot} src={'/bots/' + bot + '.png'} alt="" />)}
    </div>
    <div><b>Agent activity</b><div>Calls and handoffs will appear here.</div></div>
  </div>;

  const team = assignment(history);
  const manager = team[0].agent === 'manager' && team.length > 1;
  const returned = manager && latest.agent === 'manager' && latest.state !== 'started';
  const active = ended ? [] : pending;
  const otherCalls = active.filter(call => call.sequence !== latest.sequence);
  const working = (agent: Agent) => active.some(call => call.agent === agent);
  return <section className="sv-team" aria-label="Agent activity">
    <div className="sv-team-head">
      <b>Agent activity</b>
      <span data-live={active.length > 0}>{ended ? 'Ended' : active.length ? active.length + ' active' : 'Latest'}</span>
      <button type="button" aria-expanded={expanded} onClick={() => setExpanded(value => !value)}>
        History ({history.length})
        <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
          <path d="m2 4 4 4 4-4" stroke="currentColor" strokeWidth="1.5" fill="none" />
        </svg>
      </button>
    </div>
    <div className="sv-team-stage" data-group={team.length > 2}>
      <div className="sv-actors" role="group" aria-label="Agents on this command">
        {team.map((update, index) => <div key={update.agent} className="sv-seat">
          {index === 0 && manager && <svg width="20" height="12" viewBox="0 0 24 12" fill="none"
            stroke="currentColor" strokeWidth="1.5" aria-hidden="true" data-return={returned}>
            <path d="M0 6h22m-5-5 5 5-5 5" />
          </svg>}
          <Actor update={update} working={working(update.agent)} report={!ended && update.state === 'completed'} />
        </div>)}
      </div>
      <div role="status" aria-atomic="true"><Command update={latest} current={active.includes(latest)} /></div>
    </div>
    {otherCalls.length > 0 && <div className="sv-pending" aria-label="Other active calls" role="group">
      {otherCalls.map(call => <div key={call.sequence}>{agents[call.agent].name} · <code>{call.tool}</code></div>)}
    </div>}
    {expanded && <ol className="sv-history" aria-label="Recent agent events, newest first" tabIndex={0}>
      {history.map(update => <li key={update.sequence}><Command update={update} /></li>)}
    </ol>}
  </section>;
});
