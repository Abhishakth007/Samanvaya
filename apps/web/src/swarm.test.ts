import { describe, expect, it } from 'vitest';
import { poses, route, title, type Signal } from './swarm';
import { sample } from './sample';

describe('Agent playback', () => {
  const event = (type: Signal['type'], agent: Signal['agent']): Signal =>
    ({type, agent, payload:{summary:'Activity'}});
  it('assigns work without marking queued agents active', () => {
    const state = poses(sample, 4);
    expect([...state.active]).toEqual(['manager']);
    expect([...state.assigned]).toEqual(['supplier','evidence','alternatives']);
    expect(state.finished.size).toBe(0);
    expect(state.action('manager')).toBe('dispatch');
    expect(state.action('documents')).toBe('rest');
  });
  it('routes reports to the actual recipient and never infers a missing recipient', () => {
    const step = sample.findIndex(e=>e.payload.recipient_task_id==='evidence');
    expect(title(sample[step])).toBe('Supplier → Evidence');
    expect(poses(sample,step).action('supplier')).toBe('report');
    expect(route(event('task.reported','supplier'))).toBeUndefined();
    expect(route(event('task.started','supplier'))).toBeUndefined();
  });
  it('shows only the current tool and supports backward scrubbing', () => {
    const step = sample.findIndex(e=>e.payload.tool_name==='read_evidence');
    expect(poses(sample,step).action('evidence')).toBe('work');
    expect(poses(sample,step).finished.has('supplier')).toBe(true);
    expect(poses(sample,1).finished.size).toBe(0);
    expect(poses(sample,-1).active.size).toBe(0);
  });
  it('stops pending and active work on failure without issuing success badges', () => {
    const state=poses([...sample.slice(0,6),event('run.failed','manager')],6);
    expect(state.assigned.size + state.active.size + state.finished.size).toBe(0);
    expect(state.action('manager')).toBe('rest');
  });
});
