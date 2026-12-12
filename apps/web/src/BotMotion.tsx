import { useEffect, useRef, useState } from 'react';

export type Bot = 'manager' | 'supplier' | 'evidence' | 'alternatives' | 'documents';
export type Gesture = 'rest' | 'dispatch' | 'work' | 'report';
const start = { rest: 0, dispatch: 0, work: 20, report: 40 };

export function useReducedMotion() {
  const [reduced, set] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches);
  useEffect(() => {
    const query = matchMedia('(prefers-reduced-motion: reduce)');
    const change = () => set(query.matches);
    change();
    query.addEventListener('change', change);
    return () => query.removeEventListener('change', change);
  }, []);
  return reduced;
}

// Each sheet contains three 20-frame Cycles sequences, with identical endpoints.
// Only the moving actor needs a clock. A paused actor keeps its precise pose.
export default function BotMotion({ role, action, cue = 0, paused = false, className }: {
  role: Bot; action: Gesture; cue?: number; paused?: boolean; className?: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const clock = useRef({ action, cue, frame: 0 });
  const [sheet, setSheet] = useState<HTMLImageElement>();
  const reduced = useReducedMotion();
  useEffect(() => {
    const image = new Image();
    image.onload = () => setSheet(image);
    image.src = '/bots/' + role + '-motion.webp';
    return () => { image.onload = null; };
  }, [role]);
  useEffect(() => {
    const ctx = canvas.current?.getContext('2d');
    if (!ctx || !sheet) return;
    const state = clock.current;
    if (state.action !== action || state.cue !== cue) Object.assign(state, { action, cue, frame: paused ? 9 : 0 });
    function paint(frame: number) {
      const cell = start[action] + frame;
      ctx!.clearRect(0, 0, 240, 240);
      ctx!.drawImage(sheet!, (cell % 5) * 240, Math.floor(cell / 5) * 240, 240, 240, 0, 0, 240, 240);
    }
    if (action === 'rest') return paint(0);
    if (reduced) return paint(9);
    paint(state.frame);
    if (paused) return;
    let id = 0;
    const origin = performance.now() - state.frame * 50;
    function tick(time: number) {
      const frame = Math.floor(Math.max(0, time - origin) / 50);
      if (frame >= 20 && action !== 'work') {
        state.frame = 0;
        paint(0);
        return;
      }
      if (state.frame !== frame % 20) paint(state.frame = frame % 20);
      id = requestAnimationFrame(tick);
    }
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [action, sheet, paused, reduced, cue]);
  return <canvas ref={canvas} className={className} aria-hidden="true" width="240" height="240"
    style={sheet ? undefined : { background: 'center / contain no-repeat url(/bots/' + role + '.png)' }} />;
}
