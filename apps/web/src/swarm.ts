import type { Bot, Gesture } from './BotMotion';

export const names = { manager: 'Manager', supplier: 'Supplier', evidence: 'Evidence',
  alternatives: 'Alternatives', documents: 'Documents' };
export const labels = {
  'run.created': 'Run created', 'task.planned': 'Assigned', 'task.started': 'Started',
  'tool.started': 'Tool call', 'tool.completed': 'Tool result', 'task.reported': 'Report',
  'task.completed': 'Completed', 'task.failed': 'Failed', 'task.superseded': 'Superseded',
  'run.completed': 'Search complete', 'run.failed': 'Search failed',
  'source.changed': 'Source changed', 'approval.invalidated': 'Review invalidated',
};
export type Signal = {
  type: keyof typeof labels; agent: Bot;
  payload: { summary: string; tool_name?: string; recipient_task_id?: string; call_id?: string;
    error_code?: string; source_ids?: string[] };
};
export type ActivityEvent = Signal & {
  event_id: string; seq: number; workspace_id: string; run_id: string; requirement_version: number;
  task_id: string; parent_task_id: string | null; occurred_at: string; source_versions: Record<string, string>;
};

export const actors: Bot[] = ['manager', 'supplier', 'evidence', 'alternatives'];
export function route(e: Signal): [Bot, Bot] | undefined {
  if (e.type === 'task.planned' && e.agent !== 'manager') return ['manager', e.agent];
  const target = actors.find(bot => bot === e.payload.recipient_task_id);
  if (e.type === 'task.reported' && target && target !== e.agent) return [e.agent, target];
}
export function title(e: Signal) {
  const pair = route(e);
  return pair ? names[pair[0]] + ' → ' + names[pair[1]] : names[e.agent] + ' · ' + labels[e.type];
}

export function poses(events: Signal[], index: number) {
  const active = new Set<Bot>(), finished = new Set<Bot>(), assigned = new Set<Bot>();
  const event = events[index];
  for (const e of events.slice(0, index + 1)) {
    if (e.type === 'task.planned') assigned.add(e.agent);
    if (e.type === 'task.started') {
      assigned.delete(e.agent);
      finished.delete(e.agent);
      active.add(e.agent);
    }
    if (['task.failed','task.superseded','task.completed'].includes(e.type)) {
      active.delete(e.agent);
      assigned.delete(e.agent);
      if (e.type === 'task.completed') finished.add(e.agent);
    }
    if (e.type === 'run.completed' || e.type === 'run.failed') {
      active.clear();
      assigned.clear();
    }
  }
  const pair = event && route(event);
  function action(bot: Bot): Gesture {
    if (!event) return 'rest';
    if (pair?.[0] === bot) return event.type === 'task.planned' ? 'dispatch' : 'report';
    if (pair?.[1] === bot) return 'dispatch';
    if (event.agent !== bot) return 'rest';
    if (event.type === 'tool.started' || event.type === 'tool.completed') return 'work';
    if (event.type === 'task.started') return 'dispatch';
    if (event.type === 'run.completed') return 'report';
    return 'rest';
  }
  return { active, finished, assigned, pair, action };
}

// Give actual messages and tool calls time on screen even when SSE arrives in bursts.
export function duration(e: Signal) {
  switch (e.type) {
    case 'task.planned': return 1100;
    case 'task.reported': return 1450;
    case 'tool.started': return 1250;
    case 'tool.completed': return 950;
    case 'task.started': return 850;
    case 'task.completed': return 390;
    default: return 500;
  }
}
